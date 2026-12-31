Gluur
=====

YOU DO NOT NEED THIS DRIVE. To use the device:

1. Connect the network, HDMI and USB cables. The USB cable also powers the device.
2. Wait about three minutes.
3. Open https://gluur.local on a computer in the same network. The browser warns,
   because the device made its certificate itself.
4. Choose the name and password of the administrator.

DO THIS AT ONCE, ON A NETWORK THAT YOU TRUST. The first person who opens the page
becomes the administrator.

If you have more than one device, the next ones are gluur-2.local, gluur-3.local
and so on. If no such name works, look at the screen of the device: it shows the
address.


For advanced users: settings before the first start
===================================================

This is optional. Copy gluur.toml.example to gluur.toml, open it in a text editor
and follow what is written there. The device reads the file when it starts, and
removes it. result.txt says what happened. If anything in it is wrong, nothing is
imported, and as long as there is no administrator the page is closed for
everybody.

If the system is in the device itself (eMMC), you do not have this drive on your
computer. Then a memory card does the same: format it as FAT with the name GLUUR,
put gluur.toml on it, put it in the device and start that again.

Lost your password? Write [admin] with a name and a new password in gluur.toml.
That user becomes an administrator with that password. Passkeys and login codes of
that user are removed, and open sessions end.

A file with the name factory-reset (or factory-reset.txt) in the same place makes
the device as new at the next start. All settings, users and passwords are erased,
the images for the virtual drive stay. Put gluur.toml with [admin] next to it, or
the first person who opens the page becomes the administrator. If only the
password is lost, [admin] alone is enough and keeps everything else.

WHO CAN OPEN THE DEVICE OR PUT A CARD INTO IT CAN TAKE IT OVER. The files are
overwritten and removed after they were imported, but flash memory may still keep
old copies. Do not use a password here that you use elsewhere.

This drive is only 16 MB. Files for the virtual drive do not belong here. If
Windows asks to format one of the other parts, say no.
