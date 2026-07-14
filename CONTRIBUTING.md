# Contributing

Thanks for helping improve GoodLinksCTL.

Participation is subject to the [Code of Conduct](CODE_OF_CONDUCT.md).

## Before opening an issue

- Check existing issues and the current command help.
- Run `goodlinksctl doctor --json` for installation, authentication, or API
  problems.
- Remove tokens, saved-link contents, private URLs, usernames, and local paths
  from diagnostics.
- Use GitHub's private vulnerability reporting for security problems; see
  [SECURITY.md](SECURITY.md).

GoodLinksCTL is an unofficial client. Questions about the GoodLinks app or its
API behavior belong with GoodLinks support unless the CLI is sending the wrong
request or handling the response incorrectly.

## Make a change

1. Fork the repository and create a focused branch.
2. Keep the Python runtime dependency-free and compatible with Python 3.11.
3. Add or update tests for behavior changes.
4. Update command docs, schemas, and completions when their public surfaces
   change.
5. Run the complete local gate:

   ```sh
   make check
   ```

6. Open a pull request explaining the user-visible change and how it was
   verified.

Do not use a real GoodLinks token or personal library data in tests, fixtures,
issues, commits, or pull requests. Live mutation tests must use explicitly
authorized scratch records and delete only the exact IDs created by that run.

By submitting a contribution, you agree that it is licensed under the project's
MIT License.
