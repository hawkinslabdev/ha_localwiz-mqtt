# Contributing

Issues and pull requests are welcome.

## Run the tests

Build the app image and run the tests inside it:

```bash
podman build -t localwiz-mqtt ./localwiz_mqtt
podman run --rm -v ./localwiz_mqtt/tests:/app/tests:ro,Z --entrypoint python localwiz-mqtt tests/test_main.py
```

`docker` works the same way.

## Workflows

The **Tests** workflow runs the tests, the Home Assistant app linter and an image build for `amd64` and `arm64` on every push.

The **Release** workflow is started manually with a version number. The workflow runs the tests, sets `version` in `localwiz_mqtt/config.yaml`, adds the commit subjects to `localwiz_mqtt/CHANGELOG.md`, commits and tags `v<version>` on `main`, and publishes a GitHub release. Home Assistant offers the update when `version` changes.

## License

By contributing, you agree that your contribution is licensed under [EUPL-1.2](LICENSE).
