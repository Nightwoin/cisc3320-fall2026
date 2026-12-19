"""Command interface for HW6."""
import argparse
import shlex
from toyfs import ToyFS, FSError


def run_command(fs, line, image):
    args = shlex.split(line)
    if not args:
        return True
    command, rest = args[0], args[1:]
    if command in ("exit", "quit") and not rest:
        fs.save(image)
        return False
    if command == "write" and len(rest) >= 1:
        fs.write(rest[0], " ".join(rest[1:]).encode())
    elif command in ("mkdir", "rm", "cat", "stat", "ls") and len(rest) == 1:
        path = rest[0]
        if command == "mkdir":
            fs.mkdir(path)
        elif command == "rm":
            fs.rm(path)
        elif command == "cat":
            print(fs.read(path).decode("utf-8", errors="replace"))
        elif command == "stat":
            print(fs.stat(path))
        else:
            for name, size in fs.ls(path):
                print(f"{name:<28} {size}")
    elif command == "fsstat" and not rest:
        print(fs.fsstat())
    elif command == "check" and not rest:
        print("consistent" if fs.check() else "inconsistent")
    elif command in ("save", "load") and len(rest) <= 1:
        getattr(fs, command)(rest[0] if rest else image)
    else:
        raise FSError("invalid command or arguments")
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", default="disk.img")
    parser.add_argument("--format", action="store_true", help="start with an empty disk")
    args = parser.parse_args()
    try:
        fs = ToyFS(None if args.format else args.image)
    except FSError as exc:
        print(f"error: {exc}. Run with --format to create a new disk.")
        return
    try:
        while True:
            try:
                if not run_command(fs, input("fs> "), args.image):
                    break
            except (FSError, ValueError) as exc:
                print(f"error: {exc}")
    except (EOFError, KeyboardInterrupt):
        print()
        try:
            fs.save(args.image)
        except FSError as exc:
            print(f"error: {exc}")


if __name__ == "__main__":
    main()
