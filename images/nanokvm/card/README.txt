Gluur
=====

YOU DO NOT NEED THIS DRIVE. To use the device:

1. Put the card in the device while it has no power. Then connect the network, HDMI
   and USB cables.
2. Wait about three minutes. The NanoKVM PCIe restarts once by itself during the
   first start. The Cube and the Lite do not.
3. Open https://gluur.local on a computer in the same network. The browser warns,
   because the device made its certificate itself.
4. Choose the name and password of the administrator.

DO THIS AT ONCE, ON A NETWORK THAT YOU TRUST. The first person who opens the page
becomes the administrator.

If you have more than one device, the next ones are gluur-2.local, gluur-3.local
and so on. If no such name works, look in the list of devices of your router for
gluur- with four digits or letters, and open https:// with that address.

If the page says that the settings on the card did not work, see "For advanced
users" below. If you never put settings there, write the image to the card again.

If the page wants a login that you never made, you see another device, or somebody
else was faster. In the second case write the image to the card again.

Wi-Fi was not tried on a device yet. Ethernet is the safe way.


For advanced users: settings before the first start
===================================================

This is optional. Do it after the image was written to the card, and before the
card goes into the device.

1. Copy gluur.toml.example to gluur.toml and open it in a text editor.
2. Remove the # before the lines that you need, and fill them in.
3. If you want, add the other files from the list below.

The device reads them when it starts, before the network. It works the same way
later, for example if you lost your password.

With [admin] in gluur.toml there is an administrator from the first start, and
nobody else can become the first one. Use it if others can reach the device
before you.

If anything in the files is wrong, NOTHING is imported. As long as there is no
administrator, a mistake in gluur.toml also closes the page for everybody, so
that nobody else can take the device. result.txt on this drive says which line is
wrong. Correct gluur.toml or remove it, and start the device again.

With a hostname of your own the address is https://HOSTNAME.local, and not
gluur.local.

Files
-----

  gluur.toml        the settings
  authorized_keys   public SSH keys for root, one on each line. They replace
                    the keys that were added before.
  tls.crt, tls.key  your own certificate (with its chain) and its private key,
                    both PEM. Without them the device makes its own.

Every file is optional and can have at most 64 KB. A setting that is not there
stays as it is. After the import all these files are gone from this drive.

Windows hides the ends of file names, so a file that looks like gluur.toml can be
gluur.toml.txt. That counts as a mistake. Let the Explorer show file name
extensions and remove the .txt.

Lost your password?
-------------------

Write [admin] with a name and a new password in gluur.toml. That user becomes an
administrator with that password. Passkeys and login codes of that user are
removed, and open sessions end.

Factory reset
-------------

A file with the name factory-reset next to this one makes the device as new at the
next start. It can be empty. On Windows, factory-reset.txt works too.

- It erases all settings: users, passwords, SSH keys, network, name, certificates,
  and installed updates of the server. The images for the virtual drive stay.
- The device removes the file first. If it cannot, nothing is erased.
- After that THE FIRST PERSON WHO OPENS THE PAGE BECOMES THE ADMINISTRATOR. To be
  sure that this is you, put gluur.toml with [admin] next to the file. The reset
  comes first, then your settings, and only then the network.
- If only the password is lost, use [admin] alone, as above. It keeps everything
  else.

SSH
---

SSH is off, unless you switch it on in gluur.toml or in the web page, or there is
a key: in authorized_keys here, or built into the image. Once somebody has
switched it off, it stays off, with keys too. Log in as root, with the password of the first
administrator or with a key from authorized_keys. SSH does not ask for the
login code.

What you should know about safety
---------------------------------

- WHO HAS THE CARD HAS THE DEVICE. Anybody who can take out the card can read
  and change everything on it. On the Cube and the PCIe, the button on the device,
  held for 3 seconds from the start, also gives the whole card to the computer at
  the other end of the USB cable. The Lite does not use this button.
- The Wi-Fi password and the key of your certificate are stored on the card
  so that they can be read. They are not encrypted.
- The files are overwritten and removed after they were imported. Flash
  memory may still keep old copies. Do not use a password here that you use
  elsewhere, and destroy a card that you no longer need.
- If result.txt says that nothing was changed, your files are still here, with
  the passwords in them.

This drive is only 16 MB. Files for the virtual drive do not belong here. Leave
the other parts of the card alone. If Windows asks to format one, say no.
