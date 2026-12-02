# Nawia user guide

Nawia has two parts:

- The **command-line interface (CLI)** is used to configure Nawia, check its
  database connection, and start or connect to the application.
- The **web interface** is where researchers browse, upload, edit, and export
  database information.

The CLI does not provide a separate terminal-based version of the database
browser. Most day-to-day work happens in the web interface.

## Command-line interface

Run `nawia --help` to list the available commands. Add `--help` to a command
for its options, for example `nawia connect --help` or
`nawia config init --help`.

### Configuration commands

| Command | Purpose |
| --- | --- |
| `nawia config init` | Create a configuration for an existing PostgreSQL database and map its projects, schemas, tables, and fields. Use `--output` to choose where to save it, or `--force` to replace an existing file after keeping a backup. |
| `nawia config validate` | Check the configuration file's structure. This does not connect to PostgreSQL. |
| `nawia config test` | Connect to PostgreSQL and check the selected project's schema, mappings, columns, and relationships. The database password is entered privately and is not saved. Use `--project` for a multi-project configuration. |
| `nawia config edit` | Interactively edit an existing configuration. |

The configuration contains connection details and database mappings, not
researchers' database passwords. See the [remote PostgreSQL setup guide](./remote-postgresql.md)
for the server configuration workflow.

### Starting or connecting to the web interface

| Command | Purpose |
| --- | --- |
| `nawia web_interface` | Start the web interface on the current computer or server. Options include `--port`, `--address`, and `--headless`. |
| `nawia connect <user@server>` | Start Nawia on a remote server, forward its web port over SSH, and open the local browser. Use `--local-port` or `--remote-port` if a port is already in use. |
| `nawia connect --slurm <user@server>` | Request a Slurm compute node, start Nawia there, establish the SSH tunnel, and open the local browser. Use `--slurm-timeout` to set the node-allocation wait and `--ssh-verbose` for diagnostics. |

For example:

```bash
nawia connect fleotta@pier23.cent1.uw.edu.pl
```

or, when Nawia must run on a Slurm compute node:

```bash
nawia connect --slurm fleotta@pier23.cent1.uw.edu.pl --remote-port 8501
```

Keep the terminal open while using the web interface; press Ctrl+C to stop the
connection. Database credentials are entered in the browser's sidebar, not
included in the command. See the [SSH connection guide](../README.md#connect-through-ssh)
for setup details.

### Other commands

- `nawia --dry-run parse ...` is experimental. It can inspect configured FASTQ
  and BAM folders and summarize the actions it would take, but database update
  functionality is incomplete.
- `nawia web` is a placeholder. Use `nawia web_interface` or `nawia connect`.

## Web interface

After the application opens in the browser:

1. Enter your PostgreSQL username and password in the **Database Access**
   sidebar. The password is not saved in Nawia's configuration.
2. Select the active project in the sidebar. The selected project determines
   the schema used by the pages.
3. Use the navigation groups—**Management**, **Data Entry**, **Deep Dive**, and
   **System**—to open a page.

Each page below has a screenshot placeholder for you to replace with your own
screenshot.

### Home

Search for one or more individual IDs by entering comma-separated values. The
page shows matching records in a table, 15 records per page, and an interactive
map of the samples with coordinates. Selecting rows in the table filters the
map to those individuals.

> **Screenshot placeholder:** Add a screenshot of the Home page here.

### Full Database

Choose a table from the active schema to display its records. Use the download
button to export the selected table as a TSV file.

> **Screenshot placeholder:** Add a screenshot of the Full Database page here.

### Upload Excel

Download the active schema's Excel upload template, regenerate it if the
database schema has changed, and upload a completed `.xlsx` file. Nawia reports
upload errors on the page.

> **Screenshot placeholder:** Add a screenshot of the Upload Excel page here.

### Edit Entries

Choose a table and edit its existing rows in the browser. **Save all changes**
writes the edits to the live PostgreSQL database. Review changes carefully and
create a backup before editing important records.

> **Screenshot placeholder:** Add a screenshot of the Edit Entries page here.

### Sample View

Search for an individual ID to see its available records across three tabs:

- **Context & Origin** — archaeological period, grave information, contact
  details, and a map when coordinates are available.
- **Lab Process** — processed materials, DNA extractions, and library
  preparation records.
- **Sequencing Results** — read counts, endogenous DNA metrics, and FASTQ
  details when available.

> **Screenshot placeholder:** Add a screenshot of the Sample View page here.

### Project View

Select a project ID to view project-level totals, including individuals,
extractions, libraries, and average endogenous DNA. The **Analytics** tab
visualizes sample distribution by site and material; **Sample List** shows
project records and provides a CSV download.

> **Screenshot placeholder:** Add a screenshot of the Project View page here.

### Explore Data

Create read-only exploratory charts from tables in the active schema. Choose a
table, chart type, and fields to build a histogram, box plot, bar chart, scatter
plot, or line chart, depending on the available columns. Nawia reads at most
10,000 rows for a chart, so treat results as exploratory rather than
statistically representative.

> **Screenshot placeholder:** Add a screenshot of the Explore Data page here.

### Backup

Download available daily and monthly PostgreSQL dump, Excel, and SQLite export
files, or run a manual backup. Backups are not scheduled automatically.
PostgreSQL dumps require `pg_dump` and appropriate PostgreSQL password-file
configuration on the computer running Nawia. SQLite files on this page are
exports; Nawia does not use SQLite files as a live database source.

> **Screenshot placeholder:** Add a screenshot of the Backup page here.

### Configuration

Review and edit project names, schemas, and backup directories. The page also
shows PostgreSQL foreign-key relationships, lets you edit table hierarchies
using discovered relationships, validates the configuration, tests it against
the database, and provides a JSON preview before saving.

Saving configuration does not create or alter PostgreSQL tables.

> **Screenshot placeholder:** Add a screenshot of the Configuration page here.
