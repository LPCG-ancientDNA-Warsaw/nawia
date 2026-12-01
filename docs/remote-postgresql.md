# Remote PostgreSQL connection

Nawia can run on a server that can reach PostgreSQL, while its web interface is
forwarded to your computer over SSH.

## One-time server setup

1. Install Nawia on the server and make sure the `nawia` command is available
   to non-interactive SSH commands.
2. Create and test the Nawia configuration on the server with `nawia config
   init` and `nawia config test`. The PostgreSQL host and port in that
   configuration must be reachable from the server.

## Connect

On your computer, run:

```sh
nawia connect <your-ssh-destination>
```

For example, `<your-ssh-destination>` can be `user@server` or an alias in your
SSH config. Nawia opens its web interface in your local browser and keeps the
SSH session alive until you press Ctrl+C. The default local and remote web
port is 8501; use `--local-port` or `--remote-port` if either port is occupied.

This connection mode supports PostgreSQL. SQLite database files are not
currently supported as a Nawia data source.
