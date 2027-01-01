# CLAUDE.md

## Read the handbook first
Before each kind of work below, read its file in the S-Locator handbook, `F:\git\s_locator\company_documents\handbook\`,
and follow it. Read only the files that match the task.

| Work | Read first |
|---|---|
| Screens, layout, text on screen | `ui.md` and `ux.md` |
| Research, comparing ways to build something | `researcher.md` |
| Prices, plans, what to charge | `pricing.md` |
| Paid APIs, test runs that spend money, running costs | `cost.md` |
| Page speed, phone performance | `speed_reviewer.md` |
| Whether a new feature or idea is worth doing | `challenger.md`, then `product_fit.md` (its own feature or part of one we have) |
| Shaping an idea into a plan | `pm.md` |
| Sign-ups, first use, turning users into payers | `plg.md` |
| Website pages, llms.txt, being found by AI assistants | `geo_aeo.md` |
| The MCP server (`slocator_mcp`) | `mcp_builder.md` |
| Launch visuals, images, brand | `visuals.md` |

Guidance for Claude Code when working in this repository.

## Check what already exists before suggesting or building
Before suggesting, designing or building anything, search the latest `origin/dev` (`origin/main` in a repository
with no `dev`) for what already does it, in this repository and in the repositories it works with (their checkouts
are in `F:\git`). Check `dev` only, not `main` as well. List what you found, with file and line, then shape the idea
as a change to that, so it fits what exists instead of adding a new or duplicate piece. Never say something exists or
is missing from memory, notes, a summary or an old branch: look at the code on `dev` first.

## Fail-Fast First

Write code that fails immediately on unexpected input instead of silently recovering.
All services inside this project are expected to honor their documented data contracts.

## prefer explicit over implicit

## perfer explicit variable names even if long multi word up to 6 words over implicit short names

## avoid creating too many small functions, combine functions if they do the same thing into 1 function with multiple parameters

## avoid using envronment variables when possible , perfer config.py, or json

## avoid defining functions within functions

## avoid use args and kwargs when possible, perfer pydantic objects with hints as function paramters

## perfer to use inhertance in of pydantic models rather than creating nearly duplicate models

## prefer DRY code

## Rules

1. **Trust the contract.** Assume every helper, microservice, and endpoint returns data in the documented schema. Do not add defensive checks for shapes that Pydantic already validates.

2. **Minimal `try/except`.** Only use `try/except` when the exception is part of the intended control flow (e.g., retry loops). All other errors must propagate. intended control flow means the code takes a different action afterwards, not merely a nicer message. A try/except or validation message is justified only if the program takes a different action afterwards (retry, fallback, cleanup). If the result is "print and exit", let the original exception propagate.

3. **No `.get()` or `getattr()`.** Access dictionary keys and object attributes directly. If a key or attribute is missing, the code should fail loudly so the contract bug is found.

4. **Minimal `if` statements.** Prefer:
   - Pydantic validators for input validation.
   - List/dict comprehensions and generator expressions.
   - Shapely/NumPy vectorized operations for geometry.
   - Direct boolean expressions.

5. **Minimal `isinstance`.** Pydantic enforces request/response models at the boundary. Do not check types inside business logic. Convert raw JSON into Pydantic models as early as possible and work with typed objects afterwards.

6. **Explicit required fields.** If a value might be missing, declare it as a required Pydantic field or give it a sensible default. Do not write fallback logic for `None` unless the model explicitly allows it and the fallback is part of the domain logic.

7. **Validate at the boundary.** Let FastAPI + Pydantic validate incoming requests. Return clear HTTP exceptions only for domain-level errors that Pydantic cannot express. Validate at the boundary with Pydantic only. Every entry point (CLI arguments, config and secret files, CSV rows, LLM replies) parses once into a Pydantic model. Express rules in the model (PositiveInt, Field(gt=0), Literal, field_validator). Never write argparse type= converters, manual range checks or custom error messages for them. A ValidationError is the error.

8. **No silent defaults.** Do not swallow errors with empty returns, `pass`, or `None` defaults to hide problems.

9. **prefer explicit multi line if statment rather than same line** use multi line rather than single line if statments and for loops.
that means no list comprehension nor for loop in one line


### not this 
stale_layer_ids = [
        layer_id for layer_id in user_layers if layer_id not in dataset_info_by_layer
    ]


### do this instead
stale_layer_ids = []
for layer_id in user_layers:
    if layer_id not in dataset_info_by_layer:
        stale_layer_ids.append(layer_id)



### NOT THIS
gap_polygons = await _coverage_polygons_for_points(
        [point_features[i] for i in gap_idx], req
    )

### USE THIS
gap_point_features = []
for i in gap_idx:
    gap_point_features.append(point_features[i])

gap_polygons = await _coverage_polygons_for_points(
    gap_point_features,
    req,
)


## Example

Prefer:

```python
contours_minutes: list[int] = req.contours_minutes
total_area_km2 = sum(geod_area_km2(g) for g in polygons)
```

Avoid:

```python
contours_minutes = req.get("contours_minutes", [10])
if contours_minutes:
    total_area_km2 = 0
    for g in polygons:
        if isinstance(g, Polygon):
            total_area_km2 += geod_area_km2(g)
```




## Scope

These rules apply to all new code written for the project unless explicitly overridden by the user.

## Branches: the owner squash-merges, so branch from dev
The owner squash-merges pull requests. So every new branch starts from the latest `origin/dev` (`origin/main` in
repositories with no `dev`): `git fetch origin` then `git switch -c <name> --no-track origin/dev`. Never start a
branch from another feature branch, even one whose pull request is still open, and never from whatever branch the
folder happens to be on. A branch built on another branch conflicts as soon as the lower one is squash-merged,
because `dev` then holds the same changes under a different commit.
- If a feature truly needs code that is not merged yet, say so before starting, and name the pull request it waits
  on in its own pull request's description.
- After the lower pull request is squash-merged, first check that `dev`'s files equal the lower branch's last commit
  (`git diff <lower branch's last commit> origin/dev` is empty) and that the upper branch contains that commit. Then
  `git merge -s ours origin/dev` into the upper branch: it keeps the upper branch's files exactly. Do not take the
  upper side only for conflicts: git's automatic merge can paste `dev`'s copy of moved code a second time without
  reporting a conflict. Check that `git diff <its last pushed commit> HEAD` is empty, then push normally (no force-push).
