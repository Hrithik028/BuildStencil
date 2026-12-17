# Persistent tools and mission recovery

## Ticket counter

Studio's [ticket brief](examples/tickets.json) targets the Python sqlite3 runtime. From the repository root in an activated environment, prepare the image and run the generated application with the following commands.

~~~powershell
python -m buildstencil.containers --prepare sqlite
Expand-Archive artifacts/tickets-preview.zip artifacts/ticket-demo
docker compose -p ticket-demo -f artifacts/ticket-demo/compose.yaml up --build -d --wait
docker compose -p ticket-demo -f artifacts/ticket-demo/compose.yaml exec -T app python -I -c "import urllib.request as u; print(u.urlopen('http://127.0.0.1:8000/tickets').read())"
docker compose -p ticket-demo -f artifacts/ticket-demo/compose.yaml down
~~~

To generate another counter with up to 14 model calls, run `python -m docs.examples.adaptive --input docs/examples/tickets.json --live`. Use [offline staging](operations.md) with its database, ID and release to export a fresh Compose package.

The [saved run](../artifacts/adaptive/513901af74eb/report.json) took seven calls. It uses a primary key to reject duplicates, a transaction to commit each ticket and PRAGMA user_version to initialize the database once. After container replacement the tested preview still counted the original record and returned HTTP 409 for its duplicate.

Set runtime to sqlite in a Studio web or API mission. Studio expects app.py and storage.txt containing stencil-sqlite-v1. Generated code opens the STENCIL_DB path. Verification and the temporary gateway use an isolated 16 MiB memory filesystem. The offline Compose export uses a persistent named volume scoped to the project and release digest. Keep the same project name to reopen it. Each new release starts with a different volume. Back up application data separately and validate migrations before moving real records. The compose preview has no network access, public port or automatic data transfer across versions.

In a separate concurrency check, 15 requests submitted the same new ticket across five threads. Exactly one returned HTTP 201, the remaining 14 returned 409 and the stored count rose from one to two.

## Mission disaster recovery

Stop writers or choose an idle mission store. Use fresh destination paths. A successful backup prints a SHA-256 digest. Keep that digest separately from the snapshot.

~~~powershell
$digest = python -m buildstencil.backup $db $snapshot
python -m buildstencil.backup $snapshot $freshFolder --restore $digest
~~~

The first command copies the mission database with SQLite's backup API, checks release archives against their Git commits and saves managed branches in Git bundles. Pending checkouts, active leases and missing product histories block export. Restore verifies the expected manifest digest, each file, database integrity, repository connectivity and linked release contents before publishing a fresh directory. Reopen missions.db from the new directory only after stopping any other copy of the scheduler. A backup contains private data in plaintext. Use protected storage. Keep external app volumes, job queues, signing keys and the service configuration in separate backups.

A cross-drive drill copied the synthetic duration mission from E to C and restored it to a new directory on E. Release A-2 retained its original digest and verified status. A separate copied database missing its original product history failed the backup check as intended.

## Desktop tools

~~~powershell
python -m buildstencil.desktop artifacts/adaptive/136f88168051/A-2.zip
~~~

Enter one duration per line and use Run tool or Ctrl+Enter. The native Tk window requires a Python installation with Tk and a local Docker engine. It replays the selected release and runs the generated text tool inside Docker. A hidden-window integration test entered 30:15 and 42:50 and received 1:13:05 with the expected newline. This is a desktop host for text transformations. Custom mobile apps and standalone platform installers remain outside the supported formats.

## Public web research

For a known public HTML page, set BUILDSTENCIL_PUBLIC_PAGES to a space-separated set of exact HTTPS URLs in the service environment. In public_sources use provider `page` and query equal to the approved URL. The mission must opt into provided_and_public. The reader rejects redirects, nonpublic addresses, credentials, query strings, fragments and non-HTML responses. It accepts UTF-8 pages up to one MiB and extracts up to 4,000 characters. Deep mode extracts up to 32,000 characters per page and can follow the first distinct approved link on the same host. Each request reserves one download. A live check retrieved the Python CSV documentation. Search credentials are separate.

For the optional [Brave Search API](https://api-dashboard.search.brave.com/documentation/services/web-search), provide BUILDSTENCIL_BRAVE_KEY through the service environment. Use research_mode provided_and_public and an entry such as the following in public_sources.

~~~json
{"provider":"web","query":"public ticket counting practices","deep":true}
~~~

Only the supplied public query goes to the fixed search endpoint. The adapter stores up to three HTTPS search excerpts and their locators. Deep mode requests extra excerpts. It does not follow arbitrary links. Results are untrusted evidence and may be incomplete. Confirm your subscription and data retention terms before using this option. Fixture tests covered header isolation, response parsing and missing credentials. No live subscription was used.
