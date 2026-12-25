# v0.1.0 preview notes

This preview includes synthetic stdio browsing, scoped Immich v4.0.0 browsing, reviewed local writer operations and an opt-in remote ChatGPT editing pilot. Start with the [generated demo](../README.md#try-the-demo), then use a dedicated test account for the [Immich or ChatGPT profiles](COMPATIBILITY.md).

- Find a photo and show numbered previews, contact sheets and inline comparisons.
- Ask ChatGPT to edit the selected preview. The tested configuration returned the actual native PNG automatically through MCP.
- Approve the exact output at the operator terminal. The publisher creates a separate asset, preserves the source capture time and verifies the saved bytes. SunHive's receipt keeps the original link after a restart.
- Protect the original. The verified pilot saved one version and retrieved both images inline. The existing stdio profiles remain available for workflows that run locally.

The ChatGPT flow needs a qualified OAuth client, a supported attachment origin for the connected client and an operator available for separate disclosure and save approvals. SunHive revalidates the request's OAuth grant after terminal review and before dispatching a save. It uses no OpenAI API key. The observed pilot establishes the round trip for one connected configuration. Refer to the [compatibility matrix](COMPATIBILITY.md) before using another client or server version.

Use the [security policy](../SECURITY.md) for private reporting and the [recovery checklist](RELEASE_CHECKLIST.md) to investigate a failed or uncertain save.
