# DNA Workbench Suite on Debian

Install the downloaded package from its containing directory. APT resolves the listed runtime dependencies.

```sh
sudo apt install ./dna-workbench_2.1.10-4_all.deb
dna-workbench commands
```

For an MCP client, configure `/usr/bin/dna-workbench` as the command and `mcp` as the only argument. This launches the server over standard input and output. No daemon runs at boot.

Open `dna-workbench serve` in one terminal and run `dna-workbench call sample.info` in another to read the synthetic fixture manifest. The service is required for data commands. `dna-workbench commands` and `dna-workbench schema sample.info` also work offline. The package owns the application template in `/usr/lib/dna-workbench`. The first run prepares a writable workspace at `~/.local/share/dna-workbench`. Upgrades preserve user-created data and stop on manual changes to application files. Optional analysis engines are not included.

## Build from this checkout

Use a clean Git checkout on Linux with Python 3.11 or newer, Git and dpkg-dev. Run as an ordinary user. Use an empty destination and install the listed package dependencies before running the isolated CLI and MCP check.

```sh
python3 -IB packaging-deb/build.py dist
python3 -IB packaging-deb/check.py dist/dna-workbench_2.1.10-4_all.deb
```

Use `sudo apt remove dna-workbench` to remove the package. Your account's settings and data remain on disk.
