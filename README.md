# Nawia

Nawia is a PostgreSQL-backed lab database browser and management tool. The
supported package and CLI live in `nawia/`. The project was previously named
Kampos; its obsolete source folder has been removed.

## Install

You need Python and Git. Install the latest code from the public Git repository:

```bash
python -m pip install "git+https://github.com/LPCG-ancientDNA-Warsaw/nawia.git@main"
```

On Windows, `py -m pip` can be used instead of `python -m pip`.

The Git install is needed on the server to run the web app. On a PC, it is
needed only if you want to use the `nawia connect` helper; a direct SSH command
is also documented below and does not require installing Nawia on the PC.

For development, clone the repository and install it in editable mode:

```bash
git clone https://github.com/LPCG-ancientDNA-Warsaw/nawia.git
cd nawia
python -m pip install -e .
```

The project dependencies are declared in `pyproject.toml` and are installed
with Nawia. Check that the command is available:

```bash
nawia --help
```

If the command is not found, make sure Python's scripts directory is on `PATH`
or reopen the terminal after installation.

For a separate guide to the terminal CLI and browser pages, including
screenshot placeholders, see the [Nawia user guide](./docs/user-guide.md).

## Database support and configuration

Nawia currently connects to PostgreSQL. SQLite files can be created as backup
exports, but are **not** supported as a live database source.

Configuration describes the PostgreSQL connection and one or more projects:
the schema, field-to-table mappings, summary fields, table relationships,
default values, and optional backup directory. `nawia config init` is a guided
setup for an existing PostgreSQL schema. It inspects the database and saves a
configuration; it does not create or alter database tables. Database
credentials entered during setup are not saved.

Configuration commands:

```bash
nawia config init
nawia config validate
nawia config test
nawia config edit
```

- `init` connects to PostgreSQL and helps choose a schema, project, and field
  mappings. Use `--output PATH` to choose the config file, `--template PATH`
  for a custom template, or `--force` to replace an existing config while
  preserving a backup.
- `validate` checks the config structure without connecting to PostgreSQL.
- `test` prompts for PostgreSQL credentials and checks connectivity, mappings,
  columns, and table relationships. Credentials are not saved. Use
  `--project NAME` when selecting a project from a multi-project config.
- `edit` interactively edits the connection or project settings, mappings,
  summaries, hierarchies, defaults, and user filename patterns.

`nawia config --help` and `nawia config <command> --help` show all options.
The config path can be explicitly set with `NAWIA_CONFIG`. Otherwise Nawia
prefers a `config.json` in the current directory, then the platform's per-user
config directory.

## Connect through SSH

For the LPCG PostgreSQL server, Nawia runs on `pier23`, which can reach the
database, and SSH forwards the web interface to your PC.

### One-time server setup

1. Install Nawia on `pier23` using the Git installation command above.
2. Ensure the `nawia` command is on `PATH` for non-interactive SSH commands.
   The `connect` command invokes it remotely.
3. On `pier23`, run `nawia config init`. Set the database host to
   `dbengine003.cent.uw.edu.pl` and port to `22103`; enter the database name
   and configure the project/schema mappings.
4. Run `nawia config test` on `pier23` and confirm it connects successfully.

The config used by the remote app must be on the server. A config on your PC
does not automatically configure the remote copy.

### One shared config for separate researcher accounts

By default, each Linux account has its own config at
`~/.config/nawia/config.json`. To avoid maintaining a separate copy for every
researcher, have the server administrator place one config in a shared
location, such as the shared folder we already have for sequencing data, and 
set `NAWIA_CONFIG` to that path for every remote Nawia process. The file should 
be readable by the researchers and writable only by whoever maintains the shared settings.

After that, an administrator updates the shared file once and all new Nawia
sessions use the update; restart an already-running session to reload it. The
config does not contain database passwords: each researcher enters their own
PostgreSQL credentials in the web app.

### Each time you connect

Install the updated Nawia package on your PC, then run:

```bash
nawia connect <your-Anthill-username>@pier23.cent1.uw.edu.pl
```

SSH handles your server login. Nawia opens the forwarded page in your local
browser; enter your PostgreSQL username and password in the app's sidebar.
Keep the terminal open while using the app and press Ctrl+C to disconnect.
The default forwarded port is 8501. If it is occupied, choose another local or
remote port:

```bash
nawia connect <your-Anthill-username>@pier23.cent1.uw.edu.pl --local-port 8502
```

`--ssh-port`, `--local-port`, `--remote-port`, and `--startup-timeout` are
available; see `nawia connect --help`.

### Starting Nawia on a Slurm compute node

If the login server does not have a supported Python version (like anthill 3.0...)
but Nawia is available in the compute-node login environment, use the Slurm option from
your PC:

```bash
nawia connect --slurm <your-Anthill-username>@pier23.cent1.uw.edu.pl --remote-port 8502
```

This requests one node with one CPU and 1 GB of memory, starts Nawia there,
then automatically creates the SSH tunnel and opens the page in your browser.
You do not need a second terminal or a separate manual tunnel. The remote port
can be changed with `--remote-port` if it is already in use; for example, run
`nawia web_interface --port 8502` when testing Nawia directly on a node.

The login server needs SSH and Slurm client access, but does not need to run
Nawia or Python 3. Nawia must be available as `nawia` from a login shell on
the allocated compute node, and your login account must be able to SSH from
the login server to the allocated node. Nawia uses one SSH connection from
your PC to the login server, so it does not ask for your login-server password
again to open a separate tunnel. The login server's SSH connection to the
compute node may still require node credentials, depending on the cluster's
SSH configuration. Nawia identifies the node before that SSH attempt and
allows up to five minutes for the tunnel to authenticate. Password input is
not echoed; press Ctrl+C to cancel. Temporary connection-refused messages
while the tunnel is being established are suppressed. On first connection to
a node, verify its host key fingerprint against the cluster's trusted
documentation or administrator before accepting it. If tunnel setup fails,
add `--ssh-verbose` to see SSH connection diagnostics.

If you do not want Nawia installed on the PC, run this SSH command instead:

```bash
ssh -t -o ExitOnForwardFailure=yes \
  -L 8501:127.0.0.1:8501 \
  <your-Anthill-username>@pier23.cent1.uw.edu.pl \
  "nawia web_interface --port 8501 --address 127.0.0.1 --headless"
```

Then open `http://127.0.0.1:8501` in your browser. Keep the terminal open
while using the app. Unlike `nawia connect`, this direct SSH method does not
open the browser automatically.

If Nawia is already running on the same computer as the database (or an SSH
tunnel is already open), start the local web app with:

```bash
nawia web_interface
```

This starts Streamlit on port 8501. `--port`, `--address`, and `--headless`
can be used to configure it.

## Web interface

The app prompts for a PostgreSQL username and password, then lets you select a
configured project/schema. Its navigation contains:

- **Home** — search for one or more individual IDs, browse a paginated sample
  summary, and view mapped coordinates on a map.
- **Full Database** — inspect tables in the active schema and download a table
  as TSV.
- **Upload Excel** — download or regenerate a schema-specific upload template
  and upload a completed `.xlsx` file to PostgreSQL.
- **Edit Entries** — edit rows in a selected table and save changes to
  PostgreSQL. These edits affect live database data; create a backup first.
- **Sample View** — review a sample's archaeological context, location,
  processed materials, extraction/library history, and sequencing metrics.
- **Project View** — view project totals, site/material charts, a sample list,
  and download project records as CSV.
- **Explore Data** — build read-only histogram, box, bar, scatter, and line
  charts from database tables. It reads at most 10,000 rows for a chart.
- **Backup** — manually create PostgreSQL dump, SQLite export, and Excel
  backups; browse and download existing daily/monthly backup files. Backups
  are not scheduled automatically. Up to five daily copies per format are
  retained, and the first monthly copy is kept. PostgreSQL dumps require
  `pg_dump` and appropriate PostgreSQL password-file configuration on the
  machine running Nawia.
- **Configuration** — review PostgreSQL foreign-key relationships, edit
  project settings and configured hierarchies, validate and preview the JSON,
  and save the config. This page does not create or alter database tables.

The backup page's SQLite files are exports of PostgreSQL data, not a way to
connect Nawia to a SQLite database.

## Other commands and current limitations

- `nawia --help` lists CLI commands.
- `nawia web_interface` starts the web app directly.
- `nawia connect DESTINATION` starts Nawia remotely over SSH and forwards it
  to your browser.
- `nawia config ...` manages configuration as described above.
- `nawia parse` is experimental and its database update functionality is not
  complete; do not rely on it for production updates.
- `nawia web` is a placeholder. Use `web_interface` or `connect` instead.

## Tests

Run the test suite from a clone of the repository:

```bash
python -m unittest discover -s tests
```
