Gluur: settings for the first start, and for later
==================================================

Put your settings on this drive before the first start. They are read when the
device starts, before the network. You can also change settings this way later:
switch the device off, put the card in a computer, add the files, start again.

1. Copy gluur.toml.example to gluur.toml and open it in a text editor.
2. Remove the # before the lines that you need, and fill them in.
3. If you want, add the other files from the list below.
4. Eject the card, put it in the device and switch it on.
5. Look at result.txt on this drive to see what was done, or which line is
   wrong. If anything is wrong, nothing is changed.

Files
-----

  gluur.toml        the settings
  authorized_keys   public SSH keys for root, one on each line. They replace
                    the keys that were added before.
  tls.crt, tls.key  your own certificate (with its chain) and its private key,
                    both PEM. Without them the device makes its own.

Every file is optional and can have at most 64 KB. A setting that is not there
stays as it is. After the import all these files are gone from this drive.

Windows hides the ends of file names. If result.txt speaks of gluur.toml.txt,
let the Explorer show file name extensions and remove the .txt.

The first login
---------------

Put [admin] in gluur.toml. Then you can log in at once.

Without it, the device asks for a setup code in the browser:

1. Start the device with the card in it and wait two minutes.
2. Switch it off, put the card in a computer and open result.txt on this drive.
   The code is at the end.
3. Put the card back, start the device and enter the code in the browser.

The code stays the same until the first user is made with it. After that it no
longer works, and it is gone from result.txt.

Lost your password?
-------------------

Write [admin] with a name and a new password in gluur.toml. That user becomes an
administrator with that password. Passkeys and login codes of that user are
removed, and open sessions end.

SSH
---

SSH is off, unless you switch it on in gluur.toml or keys were built into the
image. It accepts keys only, never a password.

What you should know about safety
---------------------------------

- WHO HAS THE CARD HAS THE DEVICE. Anybody who can take out the card can read
  and change everything on it. The button on the device, held while it starts,
  also gives the whole card to the computer at the other end of the USB cable.
- The Wi-Fi password and the key of your certificate are stored on the card
  so that they can be read. They are not encrypted.
- The files are overwritten and removed after they were imported. Flash
  memory may still keep old copies. Do not use a password here that you use
  elsewhere, and destroy a card that you no longer need.
- If result.txt says that nothing was imported, your files are still here, with
  the passwords in them.

This drive is only 16 MB. Files for the virtual drive do not belong here. Leave
the other parts of the card alone. If Windows asks to format one, say no.
