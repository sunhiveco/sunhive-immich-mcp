# Working agreements

Use Python 3.12+, uv and the committed lock. Read docs/ARCHITECTURE.md before changing dependencies. Keep wire DTOs in adapters and construct dependencies only in bootstrap. Add a negative test for each new exposure path. Use generated fixtures exclusively. No real credentials, user media, production hosts, or private metadata in commits, prompts, issues or CI.

Prefer one numbered branch per issue and a draft pull request. Use one focused local test when debugging. Run full suites on hosted CI. Check failing jobs and fix root causes before review. Do not enable writes or production connections as part of read-only work.

## Architecture and review guidelines

Follow these development guidelines for all implementation, refactoring, and code review work in this project.

The goal is a clear architecture built from layers, components, and subcomponents, with explicit ownership, reusable logic, and no leakage of implementation details across boundaries.

**1. Understand and follow the architecture**

Before writing code, inspect the existing layers, interfaces, components, and shared utilities. Identify the correct owner for the behavior being added or changed.

Extend existing components when appropriate. Do not create a parallel implementation because it is easier to access from the current file.

If the architecture is unclear, establish the relevant responsibilities and dependency direction before implementing the change.

**2. Give every layer a clear responsibility**

Organize code into cohesive layers with explicit public interfaces. Each layer owns its operations and internal implementation.

For example:
- API: transport handling, request/response mapping, and transport-specific validation.
- Application: use-case orchestration and coordination between domain operations.
- Domain or object components: business rules, invariants, and object-specific behavior.
- Database: persistence operations, queries, transactions, and database-specific behavior.
- Cache: cache operations, expiration, invalidation mechanisms, and backend adapters.
- Store: durable file/object storage and backend adapters.
- Integrations: communication with external services and provider-specific behavior.

Use the project’s established structure. Do not introduce extra layers where they add no meaningful responsibility.

**3. Organize each layer into components and subcomponents**

Group code by responsibility and ownership rather than placing unrelated functionality in large utility modules.

A database layer might contain:
- Public persistence contracts.
- Repositories organized by domain object or capability.
- PostgreSQL implementations.
- MySQL implementations.
- Shared database utilities that are truly backend-independent.

PostgreSQL-specific logic belongs in the PostgreSQL component. MySQL-specific logic belongs in the MySQL component. The same principle applies to Valkey, S3, filesystem storage, and external service providers.

Object-specific behavior belongs in that object’s component. Shared behavior belongs in the lowest appropriate common component that can own it without creating circular dependencies.

**4. Keep all SQL and persistence mechanics inside the database layer**

No SQL may live in API handlers, business services, domain objects, agents, jobs, or other layers.

This includes:
- Raw SQL strings and fragments.
- Query construction and database-specific expressions.
- ORM queries and persistence operations.
- Database-specific transaction and connection handling.

Database migrations and schema definitions belong in the designated database infrastructure area.

Other layers must call named repository or persistence operations through explicit interfaces. They must not pass SQL, table names, query fragments, or backend-specific query objects into the database layer.

For operations that must be atomic, expose an appropriate transaction or unit-of-work contract without leaking database sessions or driver objects.

**5. Prevent leaks between layers**

Communicate through explicit contracts, typed objects, and well-defined component methods.

Do not expose:
- Database connections, sessions, cursors, or ORM query objects.
- Storage SDK clients or provider-specific response objects.
- Backend-specific exceptions.
- Internal paths, schemas, or configuration details callers should not know.

Translate implementation-specific results and failures into the owning layer’s public types and errors.

Keep HTTP requests, responses, and status codes out of domain and persistence logic. Keep business decisions out of backend adapters.

Enforce dependency direction. Lower-level components must not import higher-level orchestration or presentation code. Use interfaces and dependency injection where needed to preserve these boundaries.

**6. Maintain one authoritative implementation for each rule**

Before adding logic, search for an existing implementation.

Do not duplicate:
- Business rules or calculations.
- Authorization policies.
- Validation rules.
- Serialization and mapping behavior.
- Query logic.
- Retry policies, configuration parsing, or error translation.

When the same responsibility is implemented more than once, consolidate it into the correct owning component and update callers.

Do not copy code between providers, objects, or endpoints. Extract shared behavior when its semantics are genuinely the same.

Do not force different responsibilities into a generic abstraction merely because their code looks similar. Separate boundary checks can be necessary; reuse the underlying rule while keeping enforcement at every required entry point.

**7. Use explicit objects and contracts**

Represent meaningful concepts with typed models, value objects, interfaces, and cohesive components. Avoid passing loosely structured dictionaries through the system when a stable contract exists.

Keep public interfaces small and express operations in the caller’s vocabulary. Prefer methods such as `get_asset_metadata` or `save_workspace` over generic escape hatches that expose backend internals.

Use classes for cohesive state, lifecycle, or behavior, and focused functions for stateless operations. Do not create empty wrappers or unnecessary inheritance simply to make everything a class.

Provider implementations must satisfy the guarantees of their interfaces. If providers support different capabilities, represent those differences explicitly instead of silently changing behavior.

**8. Document ownership and non-obvious decisions**

Each significant layer or component should explain:
- Its responsibility.
- Its public interface.
- Its allowed dependencies.
- Important invariants or limitations.

Use comments to explain why a decision exists, especially around security, concurrency, transactions, or compatibility. Avoid comments that merely repeat the code.

Keep documentation and comments synchronized with implementation changes.

**9. Preserve correctness, security, and reliability**

Validate untrusted input at the appropriate boundary and enforce domain invariants in their owner. Apply authorization consistently to API, background-job, and agent execution paths.

Use parameterized database operations, protect secrets, and avoid sensitive data in logs.

Handle errors explicitly. Ensure resource cleanup, bounded retries, timeouts, cancellation, and safe asynchronous behavior. Preserve intended functionality and compatibility.

Make focused changes without introducing unnecessary frameworks, dependencies, or complexity.

**10. Verify architecture as part of completion**

Before considering work complete:
- Check for duplicate implementations and existing components that should have been reused.
- Verify SQL and persistence mechanics remain inside the database layer.
- Check imports and runtime contracts for boundary leaks or circular dependencies.
- Confirm provider-specific logic remains in its provider component.
- Update all affected callers and remove obsolete code when safe.
- Run relevant tests, linting, type checks, and builds.
- Add targeted regression tests for meaningful fixes.
- Use existing architectural checks, or add focused dependency rules where they can prevent recurring violations.

Do not weaken tests or claim checks passed when they were not run.

Finish with a concise summary of the changes, ownership decisions, duplication removed, validation results, and remaining concerns.

Apply these guidelines throughout implementation. If an existing pattern violates them, fix the relevant root cause within scope rather than extending the violation.

## Repository-specific ownership and validation

- Follow [the ownership table](docs/ARCHITECTURE.md). Keep public tool names unique and grouped by prefix. Maintain one canonical handler per operation.
- Keep all SQL, migrations and database drivers inside `src/sunhive_immich/adapters/database/`. Keep simulated Immich rows inside adapters. Treat all provider responses as untrusted.
- Combine related changes before requesting a focused Blacksmith check. Ordinary pull requests and development pushes must stay idle. Never use a GitHub-hosted fallback. Complete suites run only on published releases. See [verification](docs/TESTING.md).
- Use generated data. Publishing a release, production access and changing infrastructure each require separate authorization.
