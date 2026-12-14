# Migrations and rollback

Apply schema before new processes take traffic. The Compose web container runs `manage.py migrate` and the worker and beat start with `RUN_MIGRATIONS=false`, so one process owns the schema change.

## Expand, then contract

A release that old code can still run is safe to roll forward while previous processes are alive.

1. Expand: add a nullable column, a new table, or a new index. Do not rename or drop a column the running release reads.
2. Deploy the release that writes the new shape and still reads the old one.
3. Contract in a later release: drop the old column only after every process is on the new release.

`python manage.py check_migrations` refuses a project migration that Django cannot reverse (`RunPython` or `RunSQL` without a reverse). The release workflow runs it before building an image.

## Roll back an expand release

1. Shift traffic back to the previous image. Leave the new schema in place until the old image is serving.
2. Unapply the expand migration with the command `check_migrations` prints, for example `python manage.py migrate imports 0009_edit_locks`.
3. `GET /health/ready/` must return 200 before the rollback is finished.

A contract release that dropped a column is not reversed in place. Restore the database backup taken before that release, then deploy the previous image.

## Drill

The test `test_notifications_migration_roundtrip` unapplies the notifications app and applies it again on the test database. Run the same two commands against a disposable database before a production rollback:

```bash
python manage.py migrate notifications zero
python manage.py migrate notifications
```
