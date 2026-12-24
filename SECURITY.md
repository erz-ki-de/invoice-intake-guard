# Security

This project processes potentially sensitive XML inputs locally. The initial
version has a per-file size limit and rejects DTD and entity declarations.
It is not a security sandbox and has not received an independent security audit.

Run it in a low-privilege environment with access only to files you intend to
scan. Do not attach live business XML or unredacted command output to public
issues.

To report a vulnerability, prefer GitHub's private vulnerability reporting
if enabled on the repository. Otherwise use a private message to the
maintainer and describe the impact with fictional or minimal reproduction
material. Avoid posting exploit payloads or sensitive details publicly.
No specific response-time commitment is made.
