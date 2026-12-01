# Complexity patterns

Read only when the complexity gate finds worse than O(n log n) on unbounded input.

| Inefficient pattern | Efficient alternative |
|---|---|
| Search a list inside a loop (`x in list`, `indexOf`, `contains`) | Build a set / hash map once: O(n²) → O(n) |
| Nested loops over the same collection (matching, grouping) | Group with a hash map first, then one pass |
| Sort the whole list to get the first *k* items | Heap / partial sort: O(n log k) |
| String concatenation in a loop | Builder / `join` |
| Database or API call per item (N+1) | One batched query / bulk call |
| Same value recomputed every iteration | Hoist out of the loop or cache it |
| Regex compiled inside a loop | Compile once |
| Linear search in sorted data | Binary search: O(log n) |
| Load the whole file, then process | Stream / read line by line |
| `slice` / `copy` inside a loop | Work in place or use indices |
| Recursion recomputing subproblems | Memoize, or iterate bottom-up |
| Repeated `list.remove` / insert at front | Deque, or build a new list in one pass |

Keep the simple version when input is small and bounded (config, UI lists, fixed tables); clarity wins there.
