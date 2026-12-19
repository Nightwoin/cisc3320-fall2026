# HW6 - Toy File System

## Run

Python 3.10+ is required. No extra packages are needed.

```bash
python3 fs_shell.py --image disk.img
```

The program loads an existing image or creates a blank file system. Use
`--format` to start fresh (saving will replace the selected image).

Commands:

```text
fsstat
mkdir /docs
write /docs/a.txt hello
cat /docs/a.txt
ls /docs
stat /docs/a.txt
check
save
exit
```

Use `save other.img` or `load other.img` to choose another image. Exit saves
the current disk. Restart with the same image and run `cat /docs/a.txt` to
check persistence.

## Design

- 256 blocks of 256 bytes; 64 inodes of 64 bytes.
- Block 0 is the superblock; blocks 1 and 2 are bitmaps; blocks 3–18
  are the inode table; blocks 19–255 store data and pointer blocks.
- First-fit allocation chooses the first free inode or block.
- Each inode has 10 direct pointers and one indirect pointer with 64 entries.
  Maximum file size is 18,944 bytes.
- Directory entries are 32 bytes: 28-byte UTF-8 name and 4-byte inode number.
  Directory sizes are reported as 0. Extra directory blocks are retained
  until the directory is deleted.
- Multiple and trailing slashes are ignored. All paths must be absolute;
  relative paths, dot entries, and names longer than 28 bytes are rejected.
- The only persistent state is the disk bytearray. A lock guards each public
  operation; a temporary copy of the disk is restored if a mutation fails.
- Corrupt images are rejected; use `--format` to explicitly reformat.
- The save operation writes a temporary image then replaces the old image.

## Test

```bash
python3 -m unittest -v
```

Tests cover the lecture's allocation example, file boundaries, required error
cases, directory growth, full disk, inode exhaustion, block reuse, and
save/load. Every test runs the consistency checker.

