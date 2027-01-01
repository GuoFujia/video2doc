# video2doc development instructions

- Keep the local runtime lightweight: Python, OpenCV, requests; AI via a configurable remote vision API.
- Preserve the document's original reading order; extract visible text, crop images, represent video by a screenshot and factual caption.
- Never commit private input recordings, screenshots, API credentials, caches, or generated documents.
- Before completing a version, run tests and update the package version and CHANGELOG.md.
- Commit the tested version and create its matching Git tag; synchronize to the user's GitHub repo when access is available. Report any unsynced version honestly.
