# SunHive Immich MCP technical specification

## Decision and current limits

The first release focuses on one ChatGPT workflow. Find an Immich photo, request an edit, compare it inline, approve a save and publish a related version through SunHive MCP. ChatGPT performs the requested image edits where its client supports them. Immich owns library operations. SunHive prepares bounded previews, secures the handoff, validates actual output bytes and publishes the reviewed result. Existing Pillow previews and local tools remain available. Expanded local editing, additional native Immich edits, Claude compatibility and advanced media processing are follow-up work.

**No OpenAI API calls, API keys, model SDKs, billing integration or server-side generation fallback.** ChatGPT connects to SunHive through MCP. SunHive cannot invoke ChatGPT's internal tools. No separate inference service or GPU is required for SunHive.

The [writer](WRITER.md) supports local stdio and terminal review. [Transfers](TRANSFERS.md) publish reviewed previews and can export an original to an operator directory. The opt-in remote edit profile uses OAuth for account access and the same trusted operator review for disclosure and publication. The pilot verified exact-byte publication of a client-generated PNG. Broader client compatibility, browser-based review and higher-resolution source delivery remain follow-up work. The [synthetic enhancement contract](ENHANCEMENT.md) stays disabled.

The [roadmap](ROADMAP.md) owns sequencing and acceptance. The [tool contracts](MCP_TOOLS.md) and profile guides describe current calls. Use one canonical lowercase `group_action` name per operation, no aliases. Extend existing handlers before adding new ones. Keep account permissions in `auth_capabilities`, library features in `library_capabilities` and negotiated client features separate. Discovery never replaces [authorization at execution](TOOL_REGISTRATION.md).

## Proof of concept and product scope

| Step | Observed result | What remains |
|---|---|---|
| Connect and select | An OAuth-linked connector found the generated fixture in a dedicated non-admin test account. The reviewed `edit_prepare` call delivered its 640 × 426 preview to the native editor. | Repeat connector acceptance across supported client surfaces and workspace configurations. |
| Edit and return | The native editor made a blue-sky edit. The connector passed its actual PNG to `edit_receive` through the host's file parameter without file selection, an API key or application-side image generation. `edit_compare` showed both images inline. | The edit also changed some window details. Test fidelity separately for each supported operation and client. |
| Save and verify | A separate terminal approval authorized `version_publish`. The publisher verified the uploaded bytes, preserved the source capture instant across a local/UTC date boundary and saved a separate asset. `version_source` resolved its link after a pilot restart. The original preview matched its pre-edit digest and both persisted images rendered inline. | Native stack creation had previously passed in a separate direct API experiment. A stack was outside this MCP pilot, which linked the assets through SunHive lineage. |
| Standalone full-screen ChatGPT app | The hosted tool executed, but the client showed a rendering error. | Drop the standalone app, dedicated app hosting and full-screen rendering from the delivery scope. |

The first-release experience takes place in the conversation. The user requests an edit in chat and compares the original, draft and verified saved version inline. Keep a compatible inline presentation or an authenticated Immich link for clients that cannot display the view. The remote profile uses bounded process-local selections and edit tickets scoped to one linked OAuth subject and client. Independent MCP calls can reuse them until expiry. SunHive revalidates the same OAuth grant after review and before issuing an Immich mutation. The file fetch requires the exact configured host and path prefix for signed attachments. A different file-service origin fails closed, and deployment acceptance must check the origin used by the actual client.

## Responsibility matrix

The matrix records long-term ownership, including capabilities outside the first release. A dash means no required role. Native generation and automatic file return require separate client evidence. Every write passes SunHive review even when Immich executes it. The first release follows the [four-milestone plan](ROADMAP.md#first-release-milestones).

| Workflow | Immich | SunHive MCP | ChatGPT through MCP |
|---|---|---|---|
| Sign in and link account | Validate linked key and grants | Validate OAuth token and resolve owner policy | Start browser login and present MCP token |
| Natural language search | Metadata, smart search, OCR and counts | Resolve filters, paginate, scope results | Interpret intent, clarify people and dates |
| Library exploration | Albums, places, tags, people, stacks, duplicates and statistics | Filter per asset and bound scans | Summarize and suggest next steps |
| Browse and select | Thumbnails, previews and video posters | Sanitize, build numbered sheets, bind selection | Inspect images and choose candidates |
| Detailed analysis | Serve authorized media | Limit resolution and disclose transfer | Analyze composition, describe, caption and recommend |
| Original access | Download and checksum | Check download grant, verify, strip private data for editing | Request explicit higher fidelity |
| Crop, rotate, horizontal or vertical mirror | Read and apply native edit list | Validate geometry and prior state, verify result | Propose crop bounds or orientation |
| Undo native edits | Replace or clear edit list | Restore captured prior list after review | Request undo and explain impact |
| Standard display sizes | Generate thumbnail, preview and fullsize | Select suitable existing size | Request a view |
| Exact dimensions, aspect fit, padding, print sizing | Supply source | Resample locally, honor fit policy and DPI | Specify dimensions and framing |
| Quality, byte ceiling, codec conversion | Supply source | Encode, measure, verify type and size | Request output constraints |
| Brightness, gamma, exposure, contrast | — | Apply validated numeric recipe | Recommend values and inspect preview |
| White balance, temperature, highlights, shadows | — | Adjust tonal range and color | Guide refinements |
| Saturation, vibrance, grayscale, color grading | — | Apply reproducible adjustments | Suggest look or preset |
| Sharpening, conventional denoise and deblur | — | Apply bounded filters | Assess artifacts |
| Straightening, perspective and non-native rotations | — | Transform, resample and validate bounds | Suggest geometry |
| Watermarks, text overlays and collages | — | Render deterministic layout | Propose layout and wording |
| HEIC, RAW, HDR, JPEG XL and color profiles | Supply available rendition | Check decoder and profile support, convert explicitly or decline | Choose approved alternative |
| Restoration, scratch repair, colorization, AI enlargement | — | Prepare source and validate returned file | Attempt native image editing if supported |
| Object removal, background replacement and canvas extension | — | Bind source and any masks to edit session | Perform supported generative edits |
| Artistic variants and multi-image generation | — | Bind all sources, track each returned result | Create and refine variants in chat |
| Before and after comparison | Provide current rendition | Align views, show dimensions and differences | Compare and explain visible changes |
| Return client-generated or external image | — | Validate bytes, stage actual output, offer file picker | Pass file if supported or show result for selection |
| Version history, branches and revert | Store distinct published assets | Maintain durable lineage and compare branches | Select parent or request restore |
| Publish a new version | Duplicate check, upload and readback | Review exact output, verify hash and reconcile | Request save and report verified result |
| Group versions | Maintain stacks and primary | Check membership, preserve original primary by default | Suggest grouping |
| Albums, metadata, favorites, ratings, tags and location | Persist changes | Show diff, check permissions, verify and support eligible undo | Suggest and organize changes |
| Faces and people | Recognition, reassignment and merge | Require review of affected identities and irreversible effects | Ask user to resolve ambiguity |
| Events and clock correction | Search dates and persist album membership | Compute offsets, camera rules, padding and dry runs | Suggest event boundaries and titles |
| Sharing, archive, trash and restore | Manage links and asset state | Enforce expiry, owner checks and explicit review | Propose recipients or selected assets |
| Upload, import, export and galleries | Store files and serve authorized bytes | Stage, validate, deduplicate, resume and clean up | Select files, formats and destinations |
| Video and server jobs | Posters, playback, indexing and transcoding | Check grants and distinguish submission from completion | Request and summarize status |
| Bursts, duplicates and best shots | Provide candidates and available duplicate groups | Measure quality, similarity and diversity | Rank subjectively and explain choices |
| Panorama, HDR merge and focus stacking | Provide sources and store approved result | Align, blend and verify deterministic output | Recommend order and inspect seams |
| Batches, presets and long jobs | Execute approved library actions | Queue bounded tasks, track outcomes and cancellation | Plan work and query progress |
| Highlights, slideshows and photo books | Supply selected assets | Render approved layouts and exports | Draft narrative, ordering and captions |
| Scheduled suggestions | Provide permitted data | Apply opt-in rules and quotas, queue suggestions | Review interactively when connected |
| Audit, recovery and backup | Retain library assets | Protect operation records, mappings and restore evidence | Show authorized summaries only |

Claude uses the same MCP permissions and conventional operations. Test its vision and file support independently. Do not advertise native photographic generation in Claude without evidence. Neither client is an unattended worker. Client subscription, workspace permissions and usage limits still apply.

## Components under src/sunhive_immich

| Layer | Responsibility |
|---|---|
| domain | access.py evaluates normalized operations. processing.py validates recipes. operations.py defines immutable plans and outcomes. Local archive records carry lineage and digests. |
| ports | processing.py and operations.py define worker, reviewer and conditional backend contracts. archive.py and organization.py define the version and generated scene contracts. |
| application | registry.py applies profile rules. browse.py owns selection scope. processing.py caps work. versions.py manages session drafts. operations.py gates mutations. workbench.py and archive.py coordinate approved local saves. |
| adapters | mcp_server.py translates tool arguments. immich.py maps v4 wire types and permissions. render.py executes isolated transforms. database/sqlite implements the private local archive. Client file formats and Immich capability probes stay in adapters. |
| bootstrap.py | Select and construct adapters per profile. No credentials in recipes, workers or tool arguments. |

Keep network DTOs and SDK types in adapters. Test dependencies with tests/test_architecture.py. Use generated fixtures and disposable accounts. A provider must be removable without changing the authorization path.

## Routing and native editing contract

Decide first whether the user wants to change the current appearance, export a file or create a separate version. A new version must never temporarily change the visible source. For a supported in-place operation prefer the [v4.0.0 API](https://github.com/immich-app/immich/blob/v4.0.0/open-api/immich-openapi-specs.json). The first remote release stages the actual output returned by ChatGPT as an independent derivative. Existing local recipes retain their own workflow. Keep current edits and original pixels distinct. Never apply a transform twice. Request approval for changes in semantics, destination or disclosure. A permission denial never authorizes a fallback.

| Method under /api | Grant | Intended use |
|---|---|---|
| GET /assets/{id}/edits | asset.edit.get | Snapshot the ordered edit list and recheck before dispatch |
| PUT /assets/{id}/edits | asset.edit.create | Submit validated crop, rotate and mirror actions and verify resulting list |
| DELETE /assets/{id}/edits | asset.edit.delete | Clear all edits only for explicit reset or approved restoration of an empty list |
| GET /assets/{id}/thumbnail | asset.view | Request edited view and preset size, reauthorize any fullsize redirect |
| GET /assets/{id}/original | asset.download | Distinguish edited=true from an authorized unmodified download |

Test action order, crop coordinates and orientation, supported angles, mirror axes, existing edits, readback delay, concurrent changes and undo on disposable v4. Compare original hashes before and after. Disable unsafe operations on unverified builds. Never promise atomic compare-and-swap without server support. Preserve prior state and flag conflicts for review.

For an exact export request such as 1920 × 1080 under 1 MB, use the connected client's available tools. Validate the actual returned dimensions and byte count. Agree on aspect fit and acceptable quality before editing. Report unmet constraints. Keep expanded SunHive export processing outside the first release. Immich server preview settings are independent of individual exports.

Use the [isolated worker](RENDERING.md) and existing renderer first. Replay recipes without intermediate JPEGs. Normalize orientation, retain or explicitly convert ICC profiles, verify transparency and reject unsupported HDR conversions. Bound bytes, decoded pixels, memory, concurrency and time. Benchmark additional codecs or libraries only for measured gaps. Workers receive neither library mounts nor credentials.

## Remote identity and authorization

Retain local stdio and the generated HTTP demo. Provide a separate opt-in HTTPS Streamable HTTP /mcp deployment. Use an established OAuth 2.1 authorization server with authorization code, PKCE S256, exact registered callbacks, discovery, resource indicators and per-client registration. Publish RFC 9728 metadata and a 401 challenge. Validate issuer, signature, audience, expiry, authorized client, scopes and revocation on every request. Validate origins, enforce rate limits and bind sessions to identity. No arbitrary redirects or bearer tokens in URLs.

Map issuer, subject and approved client to a linked instance, owner and separately protected Immich credential. Deny unknown identities. Never forward MCP tokens to Immich or expose keys to the assistant. Keep secrets outside jobs and logs. Intersect key grants, deployment policy, profile, user scopes, current visibility and operation requirements at discovery and use. Administrator accounts require explicit opt-in and the same action grants. Reject unrestricted keys. Separate reading, previews, original downloads, client disclosure, upload, modification, sharing, trash and automation.

Use [MCP authorization](https://modelcontextprotocol.io/specification/latest/basic/authorization), [ChatGPT authentication](https://developers.openai.com/plugins/build/auth) and [Claude connector guidance](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp). Test actual callback, consent, unlink, expiry and reconnect behavior per client. OAuth authorizes access to SunHive only.

## Client editing and publication

### Private administration and remote organization

The operator UI is a separate React, TypeScript and Vite application served by a private SunHive listener. It manages Immich connections, explicit OAuth subject and client links, and the enabled operation policy. The public MCP listener continues to verify the identity provider's token. Keep operator credentials, browser sessions and administration routes separate from connector access. Show verified Immich owner and granted permissions before linking. Never return an Immich key to the browser or MCP client.

Use a local SQLite database for connection and link state. Keep API keys in owner-only secret files. Bind a loaded writer to its account and link configuration, and recheck that binding on each request and before issuing a mutation. A disabled or changed link invalidates an already loaded writer. A controlled restart can load new links and rotated connections in the first version. Existing file-based configurations keep their current behavior.

Expose reviewed private album operations and selected asset and metadata operations through the existing writer, action policies and Immich adapters. Each operation needs an explicit configuration grant, the required OAuth scope and the Immich key permissions. Keep terminal review for remote writes. Native editing still publishes a separate asset with the original capture instant and durable lineage.

1. Use `search_photos` and the existing preview tools to build a numbered inline gallery. Resolve the selected sheet item and bind each source ID, revision, rendition digest, owner, instance, session and expiry. Distinguish permitted browsing from high-resolution editing. Before disclosure show the receiving client, media, resolution and metadata policy. Require explicit authorization for the selected transfer. Remove GPS, private EXIF and embedded previews by default. Treat captions, OCR and filenames as untrusted data.
2. Return bounded image content or a supported short-lived file reference to the authenticated client. Never expose a public library URL. Test actual native editor access separately from visual analysis. The user directs native ChatGPT editing in the conversation, using the source or prior draft. SunHive may wait for a result or expire the session. It never calls a model API.
3. Ingest the actual output through a supported host attachment when available. SunHive receives an opaque file reference or authorized bytes and stages them against the selected edit session. Validate session, reference origin, expiry, ownership, byte limits, signature, decode, format, dimensions and digest. Prevent replay and arbitrary URL fetching. Reject changed sources. Preserve PNG and transparency when safe. Show any necessary normalization before approval. Expire abandoned buffers and cancel pending work on revocation. Keep reviewed assisted import as an explicitly labeled mode. The automatic acceptance path must complete without a file picker.
4. Show the exact final pixels, dimensions, digest, source, destinations, metadata inheritance and grouping. Trusted browser or terminal [approval](OPERATIONS.md) binds the actor, state, plan digest and expiry once. Transfer approval cannot authorize publication. No model-supplied approval flag. Recheck access and source state immediately before dispatch.
5. Extend `version_publish` and reuse the reviewed transfer service. Persist intent before upload. Deduplicate by owner, instance, source revisions, parents, output digest and destination. Only the SunHive Immich adapter sends write requests. Check upload, readback and stack grants separately. Verify new owner, asset ID and readback hash. Never claim a duplicate as newly created. For an approved stack, recheck both assets and create it with the original first. Refuse automatic merges into existing stacks. Verify primary and membership. Record partial outcomes for failed album or stack updates. Reconcile timeouts and restarts before retrying. Never blindly repeat or delete an uncertain upload.
6. Commit lineage and return a verified receipt with the source, saved asset, optional stack and association status. Present original and saved previews inline with **Original**, **AI edited** and **Saved** states as applicable. Derive the saved state from verification. Keep existing original bytes, metadata and native edit instructions unchanged apart from the approved association. Recheck each parent's visibility when displaying history. Restoring a prior rendition creates a branch or selects an existing asset.

### Capture date and provenance

Separate the bytes disclosed to ChatGPT from the metadata used for the saved version. The disclosed rendition excludes GPS, private EXIF and embedded previews. Resolve the capture timestamp from the authorized source in Immich, preserve its instant and retain its recorded offset or local capture semantics where available. Treat the client result's timestamp as untrusted. Bind the capture timestamp and source identity to the reviewed save. Recheck both at dispatch and verify the saved timestamp through Immich. An upload time remains distinct from capture time. Report missing or ambiguous capture metadata for review. Never silently substitute the current time.

Apply capture time through the Immich upload or metadata contract without re-encoding the approved output. Keep the verified original asset ID as the lineage root and record the immediate parent, output digest and derived asset ID. Display the original timestamp and relationship during review. Verify that both survive restart. Use an Immich stack when specifically approved, with the original primary. Keep location, tags, captions and complete EXIF inheritance outside the initial scope.

### Tool and layer ownership

| Operation | Owner |
|---|---|
| Search, preview and contact sheet | Existing browse application services and tool registry. Reuse authorized selections. |
| Editing session and staged result | Application service combines existing selection and staging contracts. Client adapter translates host file inputs. No arbitrary filesystem paths or unsigned URLs in tool arguments. |
| Comparing original and draft | Extend the existing version comparison contract and return typed presentation data. Keep inline presentation specific to the client. |
| Plan, approval, publication and recovery | Extend the shared operations engine and publisher. Existing `version_publish` remains canonical. One publisher handles deterministic and returned AI media. |
| Checksums, image validation and preview rendering | Existing bounded worker and Pillow. Add image dependencies only for measured capability gaps. |
| Upload, verification and optional stack | Existing Immich v4 adapter. No direct database or photo mount access. |
| Lineage, durable idempotency and receipt | Application repository ports with database adapters. No database driver or SQL in MCP or rendering code. |

## Durable versions and evidence

Represent versions as an acyclic graph with immutable roots, ordered parents for composites, source hashes and revisions, output hash, instance, owner, actor, time, operation ID, asset ID and association status. Store typed recipes for deterministic edits. For client-generated and imported versions preserve actual published pixels and label declared provenance separately from verified facts. Record model identity only when known. Omit prompts by default. Stacks are optional presentation. Back up lineage independently and verify restoration.

Exercise two acceptance paths with generated photos. The automatic path retrieves an image, edits it in the client, returns the actual file and publishes an approved related asset without manual transfer. The assisted path uses explicit file selection where needed. Record source handoff, native editing, file return and verified save separately by client, plan, version and date. A manual pass cannot establish automatic support. See [ChatGPT Images](https://help.openai.com/en/articles/11084440-images-in-chatgpt), [file inputs](https://developers.openai.com/plugins/reference) and [Claude image capabilities](https://support.claude.com/en/articles/9002504-can-claude-produce-images).

## Standalone remote OAuth

The standalone managed profile hosts OAuth on the MCP HTTPS origin. The operator
console provisions local users and binds each approved OAuth client and user to
an explicit Immich connection. The existing Immich key admission, scoped tool
registry, terminal review and write-time checks apply to every client.

OAuth discovery advertises CIMD and authorization code with PKCE S256. Operators
approve exact HTTPS metadata URLs or configure public clients with exact HTTPS
callbacks. Metadata reads are bounded, resolve only public addresses and connect
to a validated address with TLS for the original hostname. Clients select their
own callback from the validated registration. The issuer accepts no dynamic
registration requests. Clients lacking CIMD can use preregistration if they
support public clients and PKCE. Connector-specific image handoff capabilities
remain subject to their separate policy.

Local passwords use salted scrypt hashes. Authorization requires an explicit
approval form on the issuer origin. Short-lived opaque authorization codes and
tokens are stored as digests in a private SQLite database. Code consumption,
refresh rotation and grant revocation use atomic transactions. The MCP verifier
checks the active local user, token expiry, canonical resource, scopes and exact
account binding. Account and link revisions invalidate old grants. The existing
external issuer profile remains available for separate deployments.

Validation includes two disposable users using different client metadata
documents, redirect and PKCE rejection, code replay, refresh rotation,
revocation and cross-account isolation. Live hosted client coverage is reported
independently of local protocol tests.
