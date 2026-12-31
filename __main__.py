import sys


def main() -> int:
    # Import only what is needed: the command line must also work where Tkinter is not installed.
    if len(sys.argv) > 1:
        from archcoder.cli import main as cli
        return cli(sys.argv[1:])
    from archcoder.gui.app import main as gui
    return gui()


if __name__ == "__main__":
    sys.exit(main())
