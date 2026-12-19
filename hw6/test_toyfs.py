import tempfile
import unittest
from pathlib import Path
from toyfs import ToyFS, FSError, MAX_FILE_SIZE


class ToyFSTests(unittest.TestCase):
    def setUp(self):
        self.fs = ToyFS()

    def tearDown(self):
        self.assertTrue(self.fs.check())

    def fail_unchanged(self, message, operation, *args):
        before = bytes(self.fs.disk)
        with self.assertRaisesRegex(FSError, message):
            operation(*args)
        self.assertEqual(bytes(self.fs.disk), before)
        self.assertTrue(self.fs.check())

    def test_lecture_example(self):
        self.fs.mkdir("/docs")
        self.fs.write("/docs/a.txt", b"hello")
        self.fs.write("/notes.txt", b"x" * 600)
        self.assertEqual(self.fs.stat("/notes.txt")["blocks"], [22, 23, 24])
        self.assertEqual(self.fs.stat("/notes.txt")["inode"], 3)
        self.assertEqual(self.fs.fsstat()["data_blocks_used"], 6)
        self.fs.rm("/docs/a.txt")
        self.fs.write("/big.bin", b"x" * 3000)
        self.assertEqual(self.fs.stat("/big.bin")["inode"], 2)
        self.assertEqual(self.fs.stat("/big.bin")["total_blocks"], 13)
        self.assertEqual(self.fs.fsstat()["data_blocks_used"], 18)

    def test_boundary_sizes(self):
        for size, total in [(0, 0), (256, 1), (257, 2), (2560, 10),
                            (2561, 12), (18944, 75)]:
            with self.subTest(size=size):
                data = bytes(i % 251 for i in range(size))
                self.fs.write("/file", data)
                self.assertEqual(self.fs.read("/file"), data)
                self.assertEqual(self.fs.stat("/file")["total_blocks"], total)
                self.assertTrue(self.fs.check())
        self.fail_unchanged("file too large", self.fs.write, "/file", bytes(MAX_FILE_SIZE + 1))

    def test_errors(self):
        self.fs.mkdir("/docs")
        self.fs.write("/docs/f", b"x")
        self.fail_unchanged("exists", self.fs.mkdir, "/docs")
        self.fail_unchanged("not found", self.fs.write, "/missing/f", b"x")
        self.fail_unchanged("not a directory", self.fs.mkdir, "/docs/f/sub")
        self.fail_unchanged("directory not empty", self.fs.rm, "/docs")
        self.fail_unchanged("not found", self.fs.read, "/missing")
        self.fail_unchanged("name too long", self.fs.mkdir, "/" + "x" * 29)
        self.fail_unchanged("absolute path", self.fs.write, "relative", b"x")

    def test_directory_growth(self):
        for i in range(9):
            self.fs.write(f"/file{i}", b"x")
        self.assertEqual(len(self.fs.ls("/")), 9)
        self.assertEqual(self.fs.stat("/")["total_blocks"], 2)
        self.assertEqual(self.fs.fsstat()["data_blocks_used"], 11)

    def test_full_disk_and_reuse(self):
        for i in range(3):
            self.fs.write(f"/big{i}", bytes(MAX_FILE_SIZE))
        self.fail_unchanged("disk full", self.fs.write, "/too-big", bytes(MAX_FILE_SIZE))
        self.fs.write("/small", b"a")
        self.fail_unchanged("disk full", self.fs.write, "/small", bytes(MAX_FILE_SIZE))
        self.assertEqual(self.fs.read("/small"), b"a")
        self.fs.rm("/big0")
        self.fs.write("/new", bytes(MAX_FILE_SIZE))
        self.assertEqual(self.fs.stat("/new")["blocks"][0], 20)

    def test_inode_exhaustion(self):
        for i in range(63):
            self.fs.write(f"/f{i}", b"")
        self.fail_unchanged("no free inodes", self.fs.write, "/extra", b"")

    def test_reuse(self):
        before = self.fs.fsstat()
        for _ in range(30):
            self.fs.mkdir("/docs")
            self.fs.write("/docs/f", b"x" * 3000)
            self.fs.rm("/docs/f")
            self.fs.rm("/docs")
            self.assertTrue(self.fs.check())
            self.assertEqual(self.fs.fsstat(), before)

    def test_round_trip(self):
        self.fs.mkdir("/docs")
        self.fs.write("//docs//file/", b"\0hello\0" * 500)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "disk.img"
            self.fs.save(path)
            loaded = ToyFS(path)
            self.assertEqual(loaded.fsstat(), self.fs.fsstat())
            self.assertEqual(loaded.read("/docs/file"), self.fs.read("/docs/file"))
            self.assertEqual(loaded.disk, self.fs.disk)
            self.assertTrue(loaded.check())
            path.write_bytes(b"broken")
            self.fail_unchanged("invalid disk image size", self.fs.load, path)


if __name__ == "__main__":
    unittest.main()
