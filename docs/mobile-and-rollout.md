# Android previews and deployment rehearsals

## Package an Android preview

The [carton calculator](../artifacts/cartons.apk) came from this [Studio mission](examples/cartons.json) and [reviewed release](../artifacts/adaptive/cb188152f738/A-2.zip). Seven model calls produced the application. The APK runs the offline page inside an Android WebView. The manifest requests no permissions. No backend, Python interpreter or Docker engine runs on the phone.

Run these commands in the project environment with a local Docker Linux engine and Chrome. Building the packaging image downloads Debian packages. The packager runs offline without host mounts.

~~~powershell
docker build -t buildstencil-android:1 android
python -m buildstencil.android artifacts/adaptive/cb188152f738/A-2.zip "Carton Counter" artifacts/new-cartons.apk
~~~

To commission a different app, use a Studio web brief with all UI code, styles and computation embedded in index.html. Include an explicit head tag, viewport metadata and a browser journey with expected text. A server can supply the page during verification. Only the page ships in the Android asset bundle. Apps requiring server requests, other files or platform-specific integrations need a different implementation.

Export replays the reviewed ZIP, inserts an offline content policy, compares the journey with recorded observations in Chromium at 320 and 390 pixels, checks layout width, builds a DEX launcher, aligns and signs the APK, verifies the signature and compares packaged asset bytes. The recorded journey tested 53 items packed 12 per carton and got “4 full, 5 loose”. Zero size gave “Invalid”. This tests web behavior and packaging. Android device installation and WebView behavior remain unverified.

Each preview uses a new temporary signing key discarded after packaging. Keep previews separate from production distribution. A new signature cannot update an installed copy signed by another key. The saved APK SHA-256 is `2e1a7f01cd62e2cb07243d5d3e53bba88421acca8dfdba9a9c30be25f949ccad`.

## Migrate a stopped SQLite volume

Use the [ticket example](storage-and-recovery.md). Stop the app and any other writers. Keep a separate backup. Identify its Docker volume with docker volume ls. Pass the actual volume name as $source.

~~~powershell
python -m buildstencil.migrate $source docs/examples/tickets-v2.json
~~~

This command requires the local Docker engine. It rejects an active volume, nonlocal drivers, databases over 128 MiB and pending journal files. A restricted container mounts the source read-only, copies its database to a new volume and applies one to sixteen nullable columns in a transaction. The plan supplies a required schema version and a list of column names, tables and SQLite types. It cannot supply SQL. Successful execution increments user_version once and checks integrity and foreign keys. Only use the returned target on success. Failed copies stay detached for inspection.

The rehearsal preserved two rows on both volumes. The original retained version 1. The copy reached version 2 with a nullable note column. A duplicate-column test confirmed that failed migrations never publish a database at the destination path.

For a cutover, declare the returned target as an external Compose volume and mount it at /data in the intended app. Verify the app reads existing records before accepting writes. Keep the original stopped and available for rollback. Reverting after new writes requires reconciling those writes. The migration command does not switch traffic.

## Rehearse a release

~~~powershell
python -m buildstencil.canary --db $db --mission $mid --version $version --preview
~~~

The command replays the release, starts a separate short-lived Compose project and tests the health endpoint three times. No ports are published. SQLite uses temporary memory storage. Cleanup targets the new project only. The ticket counter passed all three probes. Failure injection covered failed startup, unhealthy execution and revoked eligibility.

Omit --preview to require a current observed winner. The optional --context argument accepts an explicitly selected Docker SSH context only in observed mode. Use only with an approved host authorized to receive the application source. Both local and remote rehearsal leave existing production traffic untouched. SSH deployment and production rollback have not been exercised. If the orchestrator loses connectivity, inspect the target for a remaining stencil-canary project.

## Integration tests

~~~powershell
$env:BUILDSTENCIL_LIVE_SMOKE='1'
$env:BUILDSTENCIL_DESKTOP_SMOKE='1'
$env:BUILDSTENCIL_ANDROID_SMOKE='1'
python -m pytest -q
~~~
