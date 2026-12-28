import sys


def main():
    if sys.argv[1:2] == ["hook"]:
        from .hook import main as hook

        hook()
        return 0
    from .cli import main as cli

    return cli()


if __name__ == "__main__":
    sys.exit(main())
