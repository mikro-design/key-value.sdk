# key-value.curl

Executable curl walkthroughs for the Key-Value Store API. This directory can be pushed to a dedicated repository (e.g., `homing/key-value.curl`) to keep CLI-first examples isolated from the main app.

## Prerequisites

- `curl`
- `jq`

## Quick Start

```bash
make curl-example BASE_URL=https://key-value.co
```

You will be prompted for an existing token (or you can set `TOKEN` ahead of time). The demo will then:

1. Reuse an existing token (`TOKEN` env var).
2. Store sample JSON with a timestamp.
3. Retrieve the stored payload.
4. Delete the payload (unless `SKIP_DELETE=1`).

Outputs are printed with helpful logging, and all responses are validated via `jq`.

## Environment Variables

- `BASE_URL` (default `https://key-value.co`) — target deployment.
- `TOKEN` — optional. Pre-set this if you prefer not to enter the token interactively.
- `SKIP_DELETE` — set to `1` to keep the stored payload after the run.

Example:

```bash
TOKEN=word-word-word-word-word make curl-example
```

## Continuous Integration

This repo does not currently include a dedicated curl-only workflow. If you want automated validation for this demo script, add a workflow that runs:

```bash
make curl-example BASE_URL=https://key-value.co TOKEN=$KV_TOKEN
```

## Files

- `run.sh` — orchestrates the curl workflow with error checking.
- `Makefile` — wraps the script with overridable environment variables.

## Using as a Standalone Repository

```bash
gh repo create homing/key-value.curl --public
git subtree split --prefix key-value.curl -b key-value-curl
git push origin key-value-curl:main
```

Alternatively, copy the directory to a fresh repository and push manually.
