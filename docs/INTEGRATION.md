# Disposable v4 integration

The Disposable Immich workflow uses Blacksmith only. The integration scripts require the disposable job marker, the self-hosted runner environment and an approved GitHub Actions job. These checks prevent accidental use and do not authenticate a host. Dispatch one focused check on a combined branch or run all jobs on release publication. See [verification](TESTING.md). No repository secrets or external Immich host are needed. Never run this fixture against a persistent installation.

The fixture follows the [v4.0.0 release Compose file](https://github.com/immich-app/immich/blob/v4.0.0/docker/docker-compose.yml) with the upstream PostgreSQL 19 VectorChord and Valkey 9 image digests. Media, cache and database use disposable Docker volumes. Only the API binds to an ephemeral IPv4 loopback port. The offline job disables machine learning. The ML job adds the official CPU service through ml.yml. See [M9 validation](M9.md). The offline smoke test covers metadata and rendered images. It cannot establish semantic ranking or OCR quality.

The scoped phase uses a TLS loopback tunnel and a new networkless decoder container for each image operation. The setup phase uses the original disposable HTTP endpoint for seeding and negative permission checks.

The CI setup script creates two users, generated JPEGs, a shared album, a private asset and an archived asset. It then discards the sessions and uses a synthetic reader key with asset.read, asset.view, user.read and album.read. It verifies the adapter can retrieve metadata and decode a thumbnail, that a private asset is inaccessible and that a metadata write is refused. The setup script is outside the installable package. Teardown discards the Compose project and volumes even after failures. The hosted runner is ephemeral.

On failure inspect the workflow step, service states and failing route. Avoid logging HTTP bodies, environment dumps, full Compose configuration or authentication headers. A failed image pull or startup blocks integration acceptance even when offline tests pass.

The disposable smoke job pulls images serially with bounded retries. Only the registry step receives the temporary workflow token with package read access. Its Docker configuration is removed before the fixture starts. Compose uses the downloaded images without a second pull.
