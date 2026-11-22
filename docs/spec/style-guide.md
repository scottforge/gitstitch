# Python 3.14 style guide
**Version 0.2.0**

---

## AI READING INSTRUCTION

Read `[SPEC]` and `[BUG]` blocks for authoritative guidance.
Read `[NOTE]` blocks if you need context or examples.
Treat `[?]` blocks as unverified.

## 1. Language baseline

**[SPEC]**
- Write for Python 3.14. Do not add older-version shims or use Python 3.15-only features.
- Use built-in generics and native unions, such as `list[str]` and `str | None`.
- Use `collections.abc` for runtime interfaces such as `Iterable` and `Mapping`.
- Use PEP 695 syntax for new type parameters and to simplify complex type expressions with aliases. Use `NewType` when logically distinct values with the same underlying type must not be interchangeable.
- Prefer explicit types at module and public function boundaries. Avoid `Any` except at untyped external boundaries.

**[NOTE]**
An alias should reduce repetition or clarify a meaningful concept, not add a second name for `str` or `list[int]`.
`NewType` distinguishes values to static checkers but does not create a runtime wrapper.

## 2. Annotations and typing

**[SPEC]**
- Python 3.14 defers annotation evaluation. Do not add `from __future__ import annotations` or quote forward references by default.
- Use `typing.override` on methods that intentionally override a base method, and `typing.Self` for methods returning the current instance type when appropriate.
- Prefer `isinstance()` for straightforward narrowing. Use `TypeIs[T]` for predicates that recognize exactly the values of type `T` within the input type, with `T` assignable to the input type. Use `TypeGuard[T]` when narrowing only on success is appropriate.
- Use `ReadOnly` for `TypedDict` items that callers should not reassign or delete.
- Do not add annotation introspection unless required. Use `annotationlib.get_annotations(..., format=Format.FORWARDREF)` if unresolved names must be preserved. Code that requests evaluated types still needs those names to resolve.
- Validate runtime inputs at trust boundaries. Do not use `cast` as a substitute for validation.

**[NOTE]**
Annotations describe and support static analysis; they do not validate inputs at runtime.
`ReadOnly` applies to `TypedDict` items and is checked statically.
`TypeIs` narrows both branches. `TypeGuard` narrows only the true branch.

## 3. Data, I/O, and ordering

**[SPEC]**
- Use dataclasses for structured records with multiple related fields or behavior. Prefer `frozen=True` for value objects whose fields should not be reassigned. Use recursively immutable field values when deep immutability is required.
- Read manifests with `tomllib`. Validate parsed values before constructing records.
- Use `pathlib.Path` for paths and pass subprocess arguments as a sequence rather than a shell command string.
- Use `zip(..., strict=True)` when unequal input lengths indicate a programming error.
- Specify text encodings explicitly. Prefer UTF-8 for project-controlled text and use the producer's encoding for external text. Preserve bytes for binary data, binary protocols, or data whose encoding is unknown.
- Preserve deterministic output and observable ordering. Add concurrency only for a measurable or clearly justified benefit. Define ordering, cancellation, and error handling explicitly.

**[NOTE]**
For example, use `path.read_text(encoding="utf-8")` for a project-owned UTF-8 text file, and `path.read_bytes()` when the content must remain binary.
A frozen dataclass prevents field reassignment but does not validate inputs or freeze contained objects. A tuple containing a list is still mutable through that list.

## 4. Errors and resources

**[SPEC]**
- Catch specific exceptions. Do not suppress failures unless recovery is intentional and the handled condition is explicit.
- Preserve exception context when translating errors with `raise ... from exc`.
- Use context managers for resources that require cleanup.
- Do not use mutable default arguments for per-call state. Avoid hidden shared mutable state.
- Use explicit return values and exceptions instead of ambiguous sentinels.
- Keep diagnostics separate from machine-readable output.
- Make inputs and outputs explicit. Separate I/O from logic where practical.

## 5. Public APIs and dependencies

**[SPEC]**
- Keep public APIs intentional and small. Expose only interfaces callers are meant to rely on.
- Add a dependency only when it fulfills a distinct requirement that is not reasonably met by the standard library or existing dependencies.

**[NOTE]**
Public names and behavior become compatibility commitments, so avoid exposing implementation details without a caller need.

## 6. References

**[NOTE]**
- [What's New in Python 3.14](https://docs.python.org/3.14/whatsnew/3.14.html)
- [Typing specification](https://typing.python.org/en/latest/spec/)
- [Type narrowing guide](https://typing.python.org/en/latest/guides/type_narrowing.html)
- [Python annotation best practices](https://docs.python.org/3.14/howto/annotations.html)
- [annotationlib](https://docs.python.org/3.14/library/annotationlib.html)
- [ty documentation](https://docs.astral.sh/ty/)
- [Ruff documentation](https://docs.astral.sh/ruff/)

## 7. Changelog

**[NOTE]**
- `0.2.0`: Refined typing, data, I/O, and ordering conventions. Added guidance on errors, resources, public APIs, and dependencies.
- `0.1.0`: Added concise Python 3.14 language, typing, and I/O conventions.
