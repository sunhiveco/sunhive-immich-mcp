# Preview compatibility

The v0.1.0 preview targets Immich v4.0.0. The package requires Python 3.12 or later. The release verification matrix covers Python 3.12 and 3.13. Check the evidence for the exact revision and deployment you intend to use. [Release checklist](RELEASE_CHECKLIST.md)

| Surface | Evidence and scope |
|---|---|
| Generated stdio demo | The SDK and graphical fixtures exercise discovery, search, numbered contact sheets, image display and rejection of expired selections. The [demo](../README.md#try-the-demo) uses no library credentials. |
| Scoped Immich stdio on v4.0.0 | Disposable integration exercises the pinned adapter contract, selected photo browsing and representative reviewed writes. The [local pilot](PILOT.md) and [writer](WRITER.md) use separate, explicit profiles. |
| Remote ChatGPT editing on v4.0.0 | One private OAuth-connected ChatGPT configuration verified native edit delivery, automatic PNG return, terminal review, exact-byte publication, capture time, a durable source link and both saved previews. Use the [remote pilot guide](REMOTE_EDIT.md) to qualify your client and attachment service. |
| Other client and server versions | Record separate acceptance for each version and transport before using it with your library. Claude native editing and broader Immich versions are follow-up work. |

The version link lives in SunHive's private receipt workspace. The saved image is a separate Immich asset. Native Immich stacking for the remote flow, repeated native edit chains, automatic refresh of a full-screen gallery and full-resolution source delivery are outside the preview scope. Generative edits can alter details beyond the requested change. Inspect the inline comparison before approval. [Pilot evidence](TECHNICAL_SPEC.md#proof-of-concept-and-product-scope)
