# Local AI preview approval

The application contract is disabled by default. Only synthetic tests supply a provider. No model ships with the project and no MCP tool invokes a provider.

The host must pin a reviewed local provider, model and revision, opt in to that exact identity and bind one service to one authenticated session. Enforce network isolation, no retention, a read-only model, cancellation and resource ceilings outside the provider. The Python protocol cannot enforce these deployment properties. Check model licensing, resource use, privacy and fidelity before enabling any adapter.

Each request uses one asset and one printable prompt of up to 1,000 characters and 2,048 UTF-8 bytes. The source checks access on each read. The processor normalizes JPEG pixels and strips metadata. A trusted local reviewer must display the image, exact prompt, provider and revision, local-only processing terms, time and byte limits. Only a fresh human decision can approve one generation within 60 seconds. The service rechecks access, bytes and model before dispatch. No caller approval flag or reusable approval token exists.

The provider receives only sanitized image bytes, the prompt and limits. Allow one generation per session at a time, 30 seconds for generation, 120 seconds overall and 1,500,000 bytes per JPEG. Failures never trigger retries or provider switches. Session revocation invalidates pending decisions and suppresses in-flight output. Cancel the task on disconnect to stop active work.

The processor decodes the result in its bounded worker before another access and source check. The returned AI preview includes SHA-256 digests of the normalized input and output, request ID, actor, asset and pinned model. Never log plans, prompts, images or provider exceptions. A separate visual review and save approval would be required to persist a version. This contract provides no save, upload or remote disclosure capability.
