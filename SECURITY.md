# Security policy

## Supported versions

Security fixes are made on the `main` branch and included in the next release.
Only the latest published release is supported.

## Report a vulnerability

Use GitHub's **Security** tab and choose **Report a vulnerability** to send a
private report. Include:

- the affected version or commit;
- the command and options involved, with all tokens and private data removed;
- expected and observed behavior;
- a minimal reproduction, if available;
- the practical impact for a local macOS user.

Do not include a GoodLinks bearer token, saved article contents, private URLs,
or other library data. Do not open a public issue with vulnerability details.
If private vulnerability reporting is unavailable, open an issue asking the
maintainer to enable a private contact channel and omit all sensitive details.

You should receive an acknowledgement within seven days. The maintainer will
validate the report, coordinate a fix and release when needed, and credit the
reporter unless anonymity is requested.

## Scope

GoodLinksCTL is a local macOS client that stores its persistent token in macOS
Keychain. Plain HTTP is supported only for loopback GoodLinks API hosts; remote
origins require HTTPS. Reports about token disclosure, unsafe file writes,
unexpected mutations, command injection, or bypasses of the documented limits
are in scope.

General GoodLinks app or service issues should be reported to GoodLinks through
its official support channels.
