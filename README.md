# decompdecomp

An app that decompiles games you own into C or C++ that the game's own compiler builds back to
byte-identical machine code. Helper agents write the code, a function counts as matched only when the
compiled result is identical to the game's, and the export rebuilds the game.

This is a private build, installed from this repository.

## Run

Linux x86-64, macOS 12+ (Intel or Apple Silicon), Windows 10/11 x86-64.

From a checkout of this repository:

```sh
bash packaging/install.sh
```

Or install the package directly and let it set itself up:

```sh
uv tool install --python 3.12 "decompnet @ https://github.com/BorisHeus/psp-decomp-tools/archive/refs/heads/main.tar.gz"
decomp setup
decomp
```

Projects and the database live in `~/Decomp` (`DECOMP_HOME` moves it). `decomp stop` quits the app and
every helper it started; `decomp check` reports whether this build is whole.

## Connecting an AI chat

`decomp vibe` prints a loopback MCP endpoint and a bearer token for one chat. Each chat gets its own
token; the endpoint is local unless `--tunnel` asks for a public one.

## License

AGPL-3.0-only, in [LICENSE](LICENSE). Third-party notices, including the MIT-licensed code this work
builds on, are in [LICENSE-decomp.wtf](LICENSE-decomp.wtf).
