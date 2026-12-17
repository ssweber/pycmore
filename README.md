# pycmore

Read and write the files that AutomationDirect C-more HMI programming software (CM5, v9.03) imports and exports: the tag name database, the Event Manager database, the message database and Language Edit.

Early work. The plan is in [docs/prd.md](docs/prd.md); progress is tracked in the GitHub issues.

## Development

```bash
uv sync --all-extras --dev    # Install dependencies
make test                     # Run tests
make lint                     # Lint (ruff, ty)
make                          # Install, lint and test
```

`devtools/` holds a runner that drives C-more on a hidden Windows desktop to check each format against C-more itself. It needs C-more 9.03 installed and is not part of the package.
