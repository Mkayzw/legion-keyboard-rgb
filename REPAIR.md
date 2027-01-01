# Repairing a Legion keyboard backlight stuck in "ITE Upgrade Mode"

How the dead backlight on one Lenovo Legion Slim 5 16IRH8 (82YA) was diagnosed and fixed on 1 January 2027, without replacing any parts. It is a record of one repair, not a universal fix.

> **Read this first.** Checking and reading are low risk. Writing is not: a wrong write can leave the lighting controller permanently dead. `repair_kbd_chip.py write` only accepts the exact dump it was made for, and you should not remove that check. A different fault needs its own diagnosis. No warranty.

## Symptoms

- The keyboard types normally, but the backlight never comes on.
- Fn+Space and Lenovo Vantage make no difference.
- The lighting controller reports the wrong USB ID.

The lighting controller (ITE 8295) is separate from the part that handles typing, which is why the keys still work.

## 1. Check for the same fault

In PowerShell:

```powershell
Get-PnpDevice -PresentOnly | Where-Object InstanceId -match 'VID_048D' | Format-Table FriendlyName, InstanceId
```

| ID on this laptop | Meaning |
|---|---|
| `VID_048D&PID_C984` | Lighting firmware is running. This is a different problem. |
| `VID_048D&PID_89DB` | Upgrade mode. The controller refused to start its firmware. |
| `VID_048D&PID_C982` | The normal keyboard device. Not related. |

Other models use other normal IDs.

## 2. What did not help

- Updating the BIOS. The controller has its own firmware, and it was still in upgrade mode afterwards.
- Changing settings in Windows or Vantage. Nothing can set the lights while the firmware is not running.
- Looking for a download. I found no lighting firmware published by Lenovo for this model.

Tools on GitHub for the same error are mostly made for ASUS laptops. Do not flash another model's firmware.

## 3. Read the chip

You need Python 3 on Windows. No packages.

```powershell
python read_kbd_chip.py info
python read_kbd_chip.py dump
```

`info` sends nothing to the chip. `dump` can only send the read command (`D1`). It saves the 256 KiB address range twice, as `kbd-dump-pass1.bin` and `kbd-dump-pass2.bin`.

Here the second pass stopped partway, probably because the controller restarts itself now and then in this mode. The first pass was still usable: the flash is 128 KiB and shows up twice in the range, and both copies matched.

**Back up the dump somewhere else before doing anything more.**

## 4. Check the checksum

Layout on this chip:

| Range | Content |
|---|---|
| `0x00000`-`0x01FFF` | Bootloader and upgrade mode |
| `0x02000`-`0x02001` | Stored checksum, high byte first |
| `0x02000`-`0x1DFFF` | Lighting firmware |

At startup the bytes from `0x2000` to `0x1DFFF` are added up, counting the two checksum bytes as `FF`. That sum plus the stored checksum must be 0 in 16 bits. If not, the controller stays in upgrade mode.

Save this as `checksum.py` next to the dump and run `python checksum.py`:

```python
b = open("kbd-dump-pass1.bin", "rb").read()
total = sum(b[0x2002:0x1E000]) + 2 * 0xFF + int.from_bytes(b[0x2000:0x2002], "big")
print("halves match:", b[:0x20000] == b[0x20000:])
print("error:", hex(total & 0xFFFF))
```

Here it printed `error: 0x20`.

- `0x0`: the checksum is fine, so the cause is something else.
- A single power of two, such as `0x20`: fits one bit that flipped from 0 to 1.
- `0x10000` minus a power of two, such as `0xffe0`: fits one bit that flipped from 1 to 0.
- Anything else: more than one change. This guide does not cover it.

## 5. Find the flipped bit

The checksum says which bit position is wrong, but not which byte. Thousands of bytes could be changed to make the sum right, and only one is the real fault. Fixing the wrong one would make the controller start damaged firmware, and it might then never return to upgrade mode, which is the only way in.

So the byte has to be found by comparison:

1. Lenovo publishes firmware for a similar controller, for the Legion Pro 5 16IRX9 (`y590_4area_it8295_v02`). I unpacked it, never ran it, and used it **only to compare**. It is a different version, so most of it does not line up.
2. For each byte with that bit set, clear the bit and see whether the code around it now matches the clean firmware.
3. Two early suspects, `0xC911` and `0x6475`, looked convincing but were wrong: the clean firmware has the same values there.
4. At `0x9611` the chip had `21`. With the bit cleared it is `01`, and 192 bytes in a row match the clean firmware exactly. No other place passed.
5. It makes sense in the code too. The instruction should step through memory 1 byte at a time, and had become 33.

If you do not get one clear answer backed by more than one kind of evidence, stop here.

## 6. Rewrite one block

`repair_kbd_chip.py` rewrites the 1 KiB block at `0x9400` with the same firmware, minus that bit:

1. Check that the block and the startup code match the backup.
2. Load the new data into the chip's RAM and compare the chip's own sum. Flash is not touched yet.
3. Erase the block, confirm it is blank, load the data again, program it and read it back.
4. Read the whole chip and compare it with the expected result.

It refuses to touch anything outside `0x2000`-`0x1DFFF`, so the bootloader and upgrade mode stay intact.

Commands used, sent as HID feature reports to `048D:89DB`:

| Byte | Action |
|---|---|
| `D1` | Read up to 56 bytes |
| `C1` | Load data into the RAM buffer |
| `D0` | Sum of the RAM buffer |
| `C2` | Erase |
| `C3`, then `C0` | Set the address, then program |

Before the real write, `python repair_kbd_chip.py test` ran the same code on a simulated chip: larger erase sizes, a bad RAM sum, a chip that did not match the backup, and a lost connection at 165 points. Both `test` and `write` need the original dump, which is not in this repository, so they will not run from a fresh download.

## 7. Restart the controller

It only checks its firmware when it starts. Shut the laptop down fully, unplug the charger for about 30 seconds, then start it again and press Fn+Space a few times.

Here the ID went back to `048D:C984` and the backlight worked.

## Still unknown

Why the bit flipped. It could be a weak memory cell, in which case it may happen again, so keep both the original and the repaired dump.

## Credits

The read and write commands come from [ite-upgrade-mode-fix](https://github.com/TeaFaris/ite-upgrade-mode-fix).
