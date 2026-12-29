// SPDX-License-Identifier: GPL-2.0
/*
 * The engine for encryption against the processor: the same work must give the
 * same result. Programs cannot use the engine, so this is a module. Many
 * requests with one key are open at the same time. The module only loads if all
 * is right. With dead=1 every request must end with a timeout.
 *
 * Copyright (c) 2026, The Gluur authors
 */
#include <crypto/aead.h>
#include <crypto/hash.h>
#include <crypto/skcipher.h>
#include <linux/module.h>
#include <linux/scatterlist.h>

#define SPACE	20000
#define OPEN	8

static bool dead;
module_param(dead, bool, 0);

static const unsigned int lengths[OPEN] = { 1, 16, 100, 1200, 1216, 4096, 5000, 16384 };

static struct one {
	struct aead_request *req;
	struct skcipher_request *ctr;
	struct ahash_request *hash;
	struct crypto_wait wait;
	struct scatterlist from[4], to[4];
	u8 *in, *out;
	u8 iv[16];
	int ret;
} all[OPEN];

/*
 * Three pieces and the tag. The first two end with a block unless @odd. None is
 * empty in front of others: the hashes of Linux stop there.
 */
static void pieces(struct scatterlist *sg, u8 *p, unsigned int extra, unsigned int length, int odd)
{
	unsigned int first = min(length, (length / 2 & ~15u) + odd);

	sg_init_table(sg, 1 + !!extra + (first && first < length) + 1);
	if (extra)
		sg_set_buf(sg++, p, extra);
	if (first && first < length)
		sg_set_buf(sg++, p + extra, first);
	else
		first = 0;
	sg_set_buf(sg++, p + extra + first, length - first);
	sg_set_buf(sg, p + extra + length, 16);
}

static int wrong(const char *what, unsigned int length, int ret)
{
	pr_err("gluur-crypto: %s, length %u: %d\n", what, length, ret);
	return -EIO;
}

static int gcm(struct crypto_aead *engine, struct crypto_aead *other, int key_size)
{
	struct aead_request *check = aead_request_alloc(other, GFP_KERNEL);
	u8 *plain = kvmalloc(SPACE, GFP_KERNEL), *answer = kmalloc(SPACE, GFP_KERNEL);
	u8 key[32];
	int ret = -ENOMEM;

	if (!check || !plain || !answer)
		goto out;
	get_random_bytes(key, sizeof(key));
	get_random_bytes(plain, SPACE);
	ret = crypto_aead_setkey(engine, key, key_size) ?: crypto_aead_setkey(other, key, key_size);
	if (ret)
		goto out;

	for (int turn = 0; turn < 12; turn++) {
		/* in place or not, odd pieces or not, and three things to do */
		int inside = turn & 1, odd = turn & 2 ? 3 : 0, what = turn / 4;

		for (int i = 0; i < OPEN; i++) {
			struct one *o = &all[i];
			unsigned int extra = i & 1 ? 13 : 32, n = lengths[i];
			struct scatterlist sg;
			DECLARE_CRYPTO_WAIT(wait);

			get_random_bytes(o->iv, sizeof(o->iv));
			memcpy(answer, plain, extra + n);
			sg_init_one(&sg, answer, extra + n + 16);
			aead_request_set_callback(check, CRYPTO_TFM_REQ_MAY_SLEEP,
						  crypto_req_done, &wait);
			aead_request_set_crypt(check, &sg, &sg, n, o->iv);
			aead_request_set_ad(check, extra);
			ret = crypto_wait_req(crypto_aead_encrypt(check), &wait);
			if (ret)
				goto out;

			/* 0: encrypt. 1: decrypt. 2: decrypt what somebody changed */
			memcpy(o->in, what ? answer : plain, extra + n + 16);
			if (what == 2)
				o->in[extra + n / 2] ^= 0x40;
			memset(o->out, 0, SPACE);
			pieces(o->from, o->in, extra, n, odd);
			pieces(o->to, o->out, extra, n, i & 2 ? odd : 0);
			crypto_init_wait(&o->wait);
			aead_request_set_callback(o->req, CRYPTO_TFM_REQ_MAY_BACKLOG |
						  CRYPTO_TFM_REQ_MAY_SLEEP, crypto_req_done, &o->wait);
			aead_request_set_crypt(o->req, o->from, inside ? o->from : o->to,
					       what ? n + 16 : n, o->iv);
			aead_request_set_ad(o->req, extra);
			/* keep the right answer behind the data */
			memcpy(o->out + SPACE, answer, extra + n + 16);
		}
		for (int i = 0; i < OPEN; i++)
			all[i].ret = what ? crypto_aead_decrypt(all[i].req) :
					    crypto_aead_encrypt(all[i].req);
		for (int i = 0; i < OPEN; i++)
			all[i].ret = crypto_wait_req(all[i].ret, &all[i].wait);
		for (int i = 0; i < OPEN; i++) {
			struct one *o = &all[i];
			unsigned int extra = i & 1 ? 13 : 32, n = lengths[i];
			u8 *result = inside ? o->in : o->out;

			ret = o->ret;
			if (what == 2 ? ret != -EBADMSG : ret) {
				ret = wrong(what ? "decrypt" : "encrypt", n, ret);
				goto out;
			}
			ret = 0;
			if (what < 2 && memcmp(result + extra, (what ? plain : o->out + SPACE) + extra,
					       what ? n : n + 16)) {
				ret = wrong(what ? "wrong text" : "wrong result", n, turn);
				goto out;
			}
		}
	}
out:
	aead_request_free(check);
	kvfree(plain);
	kfree(answer);
	return ret;
}

static int ctr(int key_size)
{
	struct crypto_skcipher *engine = crypto_alloc_skcipher("ctr-aes-rkce", 0, 0);
	struct crypto_skcipher *other = crypto_alloc_skcipher("ctr(aes)", 0, CRYPTO_ALG_ASYNC);
	struct skcipher_request *check = NULL;
	u8 *answer = kmalloc(OPEN * SPACE, GFP_KERNEL);
	u8 next[OPEN][16], key[32];
	int count = dead ? 2 : OPEN;	/* each waits for a second */
	int ret = -ENOMEM;

	if (IS_ERR(engine) || IS_ERR(other) || !answer)
		goto out;
	check = skcipher_request_alloc(other, GFP_KERNEL);
	for (int i = 0; i < count; i++)
		all[i].ctr = skcipher_request_alloc(engine, GFP_KERNEL);
	get_random_bytes(key, sizeof(key));
	ret = crypto_skcipher_setkey(engine, key, key_size) ?:
	      crypto_skcipher_setkey(other, key, key_size);
	/* in place or not, odd pieces or not, and a counter that passes 32 bits */
	for (int turn = 0; turn < 8 && !ret; turn++) {
		for (int i = 0; i < count; i++) {
			struct one *o = &all[i];
			unsigned int n = lengths[i];
			u8 *right = answer + i * SPACE;
			struct scatterlist sg;
			DECLARE_CRYPTO_WAIT(wait);

			get_random_bytes(o->iv, 16);
			o->iv[12] = 0;
			if (turn & 4)
				memset(o->iv + 11, 0xff, 5);
			memcpy(next[i], o->iv, 16);
			get_random_bytes(o->in, n);
			memcpy(right, o->in, n);
			sg_init_one(&sg, right, n);
			skcipher_request_set_callback(check, CRYPTO_TFM_REQ_MAY_SLEEP,
						      crypto_req_done, &wait);
			skcipher_request_set_crypt(check, &sg, &sg, n, next[i]);
			ret = crypto_wait_req(crypto_skcipher_encrypt(check), &wait);
			if (ret)
				goto out;

			pieces(o->from, o->in, 0, n, turn & 2 ? 3 : 0);
			pieces(o->to, o->out, 0, n, 0);
			crypto_init_wait(&o->wait);
			skcipher_request_set_callback(o->ctr, CRYPTO_TFM_REQ_MAY_BACKLOG |
						      CRYPTO_TFM_REQ_MAY_SLEEP,
						      crypto_req_done, &o->wait);
			skcipher_request_set_crypt(o->ctr, o->from, turn & 1 ? o->from : o->to, n,
						   o->iv);
		}
		for (int i = 0; i < count; i++)
			all[i].ret = crypto_skcipher_encrypt(all[i].ctr);
		for (int i = 0; i < count; i++)
			all[i].ret = crypto_wait_req(all[i].ret, &all[i].wait);
		for (int i = 0; i < count && !ret; i++) {
			struct one *o = &all[i];

			if (o->ret != (dead ? -ETIMEDOUT : 0))
				ret = wrong("ctr", lengths[i], o->ret);
			else if (!dead && (memcmp(turn & 1 ? o->in : o->out, answer + i * SPACE,
						  lengths[i]) || memcmp(o->iv, next[i], 16)))
				ret = wrong("ctr is wrong", lengths[i], turn);
		}
		if (dead)
			break;
	}
out:
	for (int i = 0; i < count; i++) {
		skcipher_request_free(all[i].ctr);
		all[i].ctr = NULL;
	}
	skcipher_request_free(check);
	crypto_free_skcipher(engine);
	crypto_free_skcipher(other);
	kfree(answer);
	return ret;
}

static int hash(const char *name, const char *driver, int key_size)
{
	struct crypto_ahash *engine = crypto_alloc_ahash(driver, 0, 0);
	struct crypto_shash *other = crypto_alloc_shash(name, 0, 0);
	int count = dead ? 2 : OPEN;
	u8 key[100], right[OPEN][32], result[OPEN][32];
	int ret = -ENOENT;

	if (IS_ERR(engine) || IS_ERR(other))
		goto out;
	get_random_bytes(key, sizeof(key));
	ret = key_size ? crypto_ahash_setkey(engine, key, key_size) ?:
			 crypto_shash_setkey(other, key, key_size) : 0;
	for (int i = 0; i < count; i++)
		all[i].hash = ahash_request_alloc(engine, GFP_KERNEL);
	for (int turn = 0; turn < 2 && !ret; turn++) {
		for (int i = 0; i < count; i++) {
			struct one *o = &all[i];
			unsigned int n = lengths[i];

			get_random_bytes(o->in, n);
			crypto_shash_tfm_digest(other, o->in, n, right[i]);
			if (turn)
				pieces(o->from, o->in, 0, n, 3);
			else
				sg_init_one(o->from, o->in, n);
			crypto_init_wait(&o->wait);
			ahash_request_set_callback(o->hash, CRYPTO_TFM_REQ_MAY_BACKLOG |
						   CRYPTO_TFM_REQ_MAY_SLEEP,
						   crypto_req_done, &o->wait);
			ahash_request_set_crypt(o->hash, o->from, result[i], n);
		}
		for (int i = 0; i < count; i++)
			all[i].ret = crypto_ahash_digest(all[i].hash);
		for (int i = 0; i < count; i++)
			all[i].ret = crypto_wait_req(all[i].ret, &all[i].wait);
		for (int i = 0; i < count && !ret; i++) {
			if (all[i].ret != (dead ? -ETIMEDOUT : 0))
				ret = wrong(driver, lengths[i], all[i].ret);
			else if (!dead && memcmp(right[i], result[i], crypto_shash_digestsize(other)))
				ret = wrong("this hash is wrong", lengths[i], turn);
		}
		if (dead)
			break;
	}
out:
	for (int i = 0; i < count; i++) {
		ahash_request_free(all[i].hash);
		all[i].hash = NULL;
	}
	crypto_free_ahash(engine);
	crypto_free_shash(other);
	return ret;
}

static int __init compare_init(void)
{
	struct crypto_aead *engine = crypto_alloc_aead("gcm-aes-rkce", 0, 0);
	struct crypto_aead *other = crypto_alloc_aead("gcm(aes)", 0, CRYPTO_ALG_ASYNC);
	int ret = 0;

	if (IS_ERR(engine) || IS_ERR(other))
		return -ENOENT;
	for (int i = 0; i < OPEN; i++) {
		all[i].req = aead_request_alloc(engine, GFP_KERNEL);
		all[i].in = kmalloc(SPACE, GFP_KERNEL);
		all[i].out = kmalloc(2 * SPACE, GFP_KERNEL);
		if (!all[i].req || !all[i].in || !all[i].out)
			ret = -ENOMEM;
	}
	for (int size = 16; size <= 32 && !ret; size += 8) {
		ret = ctr(size);
		if (dead)
			break;
		ret = ret ?: gcm(engine, other, size);
	}
	ret = ret ?: hash("sha256", "sha256-rkce", 0);
	if (!dead)
		ret = ret ?: hash("sha1", "sha1-rkce", 0) ?:
			     hash("hmac(sha1)", "hmac-sha1-rkce", 20) ?:
			     hash("hmac(sha256)", "hmac-sha256-rkce", 32) ?:
			     hash("hmac(sha256)", "hmac-sha256-rkce", 100);
	for (int i = 0; i < OPEN; i++) {
		aead_request_free(all[i].req);
		kfree(all[i].in);
		kfree(all[i].out);
	}
	crypto_free_aead(engine);
	crypto_free_aead(other);
	return ret;
}
module_init(compare_init);

static void __exit compare_exit(void)
{
}
module_exit(compare_exit);

MODULE_DESCRIPTION("Test of the engine for encryption in the RV1126B");
MODULE_LICENSE("GPL");
