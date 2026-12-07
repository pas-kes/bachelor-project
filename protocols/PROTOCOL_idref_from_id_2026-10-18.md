# Protocol: `IdRef` from an `Id&` (2026-10-18)

Branch `create_64bit_id_restricted_id_ref` (#3721) at `73d5b04f`, Apple clang 21, libc++, `-std=gnu++20`, Debug. Implemented later in D1b ([#3944](https://github.com/ad-freiburg/qlever/pull/3944), merged on 2026-11-21).

`ql::ranges::for_each` does not accept a function with a parameter `IdRef` on a split column. In this protocol I write down why, what I tried, what I decided, and an alternative that works without including `SplitLayoutId.h`.

Short result:

- The range algorithms also call the function with an `Id&` (the value type of the column). For a split column there is no way to build an `IdRef` from an `Id&` as long as `Id` is the packed legacy `ValueId`.
- Six sites in QLever are affected. They compile today only because `IdRef` is `Id&` in the legacy columns.
- Decision: as soon as `Id` is the `SplitLayoutId`, `IdRef` gets an implicit constructor from `SplitLayoutId&` that points to its payload and datatype. That is what D1b implemented, behind `#ifdef QLEVER_USE_SPLIT_LAYOUT`.
- Changing the value type of the split columns to a struct with separate members, or a constructor that only pretends to work, breaks other algorithms or lies about the type. I dropped these options.

## 1. Question

1. Why does `ql::ranges::for_each(column, [](IdRef id) { ... })` not compile on a split column?
2. How can the six affected sites keep working with split columns, without making the type system lie?

## 2. Background

`ql::ranges::for_each(column, f)` (like the other range algorithms) only accepts `f` if `std::indirectly_unary_invocable` holds. Among other things `f` has to be callable with

1. what `*it` yields, and
2. an lvalue of the value type of the column (`std::iter_value_t<It>&`), which is an `Id&` for both layouts.

For a legacy column `IdRef` is just `Id&`, so both hold. For a split column `*it` yields a proxy, which is fine. But an `Id&` refers to a packed `Id`, and no pair of pointers into the two arrays of a split column can be built from it. So a function with a parameter `IdRef`, `ConstIdRef` or `IdRef::Base` does not satisfy (2). `std::for_each` and range-based `for` loops do not have this requirement.

The restricted reference of #3721 did not cause this, it is the same on master (`c3aef76f`). It only added that `[](auto&& id) { id = x; }` no longer works, because an element can only be assigned to as an rvalue (`AD_FWD` is needed).

| Parameter of `f` | master `c3aef76f` | with the restricted `IdRef` |
|---|---|---|
| `IdRef` | does not compile | does not compile |
| `ConstIdRef` | does not compile | does not compile |
| `IdRef::Base` | does not exist | does not compile |
| `Id` by value | ok | ok |
| `auto&&`, body `id = x` | ok | does not compile |
| `auto&&`, body `AD_FWD(id) = x`, return type `void` | not measured | ok |
| `std::for_each` with a parameter `IdRef` | ok | ok |

The six sites: `fixBlockAfterPatternJoin` in `IndexImpl.cpp`, `IndexFormatConverter.cpp`, `remapId` in `IndexRebuilder.cpp`, `NamedCacheSecondaryVocabRewriter.cpp` and two in `JoinAlgorithmBenchmark.cpp`.

The suite `IdColumnRangesForEachTest` in `test/engine/idTable/splitLayout/IdColumnTest.cpp` reproduces it. `splitColumnWithIdRefFunctions` is the problem itself: it is skipped as long as `ql::ranges::for_each` rejects the functions, and makes the calls for real as soon as it works. The other tests guard what has to keep working: `std::for_each`, range-based `for`, `sort`, `reverse`, `lower_bound` and functions with an `Id` parameter for both layouts.

## 3. What I tried

| Option | Idea | Result |
|---|---|---|
| a | `auto&&`, `AD_FWD` and `-> void` at the six sites | works, but the lambda claims to accept an `Id&`, and `-> void` only keeps the concept from instantiating the body. Dropped |
| b | `std::for_each` or a range-based `for` at the six sites | works and nothing pretends. `remapId` has state and needs `std::for_each(col.begin(), col.end(), remapId)`, a plain loop would carry its state over to the next column |
| c | the value type of the split columns is a struct with separate members (`SplitId`), and `IdRef` gets a constructor from it (Johannes' idea) | `for_each` works, but `SplitId` does not convert to the legacy `Id`, so `sort` with an `(Id, Id)` comparator, projections, `lower_bound` and `std::vector v(begin, end)` stop compiling. Only fits when the value type is the `SplitLayoutId` itself |
| d | a constructor from `Id&` that only makes the concept true (`static_assert` in the body) | `std::is_convertible_v<Id&, IdRef>` would be true, but the conversion never works. Dropped |
| e | the constructor from `Id&` that takes `&id.payload_` and `&id.datatype_` without a condition | the same as d with a worse error message (`no member named 'payload_'`), and the test would pass in the legacy build although nothing is solved. Dropped |

## 4. Decision

When `Id` is the `SplitLayoutId`, the value type of a split column is `Id` again, and `IdRef` gets an implicit constructor from `SplitLayoutId&`. It is written with `SplitLayoutId&` and not `Id&`, so that it does not exist for the legacy `Id`:

```cpp
/*implicit*/ BasicIdRefWithRestrictedAccess(
    std::conditional_t<IsConst, const SplitLayoutId&, SplitLayoutId&> id)
    : payload_{&id.payload_}, datatype_{&id.datatype_} {}
BasicIdRefWithRestrictedAccess(const SplitLayoutId&&) = delete;
```

Then `ql::ranges::for_each(column, [](IdRef id) { ... })` works at all six sites, and so do the functions with an `Id` parameter. In D1 (split columns with the legacy `Id`, the state before the switch) the constructor does not exist, so the six sites needed option b there.

What D1b finally did: the constructor exists only with `QLEVER_USE_SPLIT_LAYOUT`, it points to `id.bits_.payload_` and `id.bits_.datatype_`, and `SplitLayoutId` declares `BasicIdRefImpl` as a friend for the access to `bits_`. The rvalue overload is deleted. The test of the constructor is `IdRefTest.referenceToAnId`, also only with the flag. This answers open question 11 of the plan.

## 5. The alternative without the include

If `IdRef.h` must not include `SplitLayoutId.h`, the constructor can get a condition: it exists only if the object has the two members `payload_` and `datatype_` with the right pointer types.

```cpp
namespace detail {
// `true` iff `T` stores a payload and a datatype in the two members `payload_`
// and `datatype_`, so that an `IdRef` (a `ConstIdRef` if `IsConst`) can point
// to them.
template <typename T, bool IsConst, typename = void>
inline constexpr bool hasSplitMembers = false;
template <typename T, bool IsConst>
inline constexpr bool
    hasSplitMembers<T, IsConst,
                    std::void_t<decltype(&std::declval<T&>().payload_),
                                decltype(&std::declval<T&>().datatype_)>> =
        std::is_convertible_v<
            decltype(&std::declval<T&>().payload_),
            std::conditional_t<IsConst, const uint64_t*, uint64_t*>> &&
        std::is_convertible_v<
            decltype(&std::declval<T&>().datatype_),
            std::conditional_t<IsConst, const uint8_t*, uint8_t*>>;
}  // namespace detail

CPP_template(typename T)(requires(detail::hasSplitMembers<T, IsConst>))
    /*implicit*/ BasicIdRefWithRestrictedAccess(T& id)
    : payload_{&id.payload_}, datatype_{&id.datatype_} {}
CPP_template(typename T)(requires(detail::hasSplitMembers<T, IsConst>))
    BasicIdRefWithRestrictedAccess(const T&&) = delete;
```

The constructor alone is not enough. Once an `Id&` converts to an `IdRef`, `id = Id::makeFromInt(1)` on a non-const `IdRef` is ambiguous between the copy assignment of `BasicIdRef` and the assignment from an `Id`. So the copy assignment has to become `const` like the one for an `Id`, and the restricted reference gets its own assignment overload. With private members (as in the final `SplitLayoutId`) the trait outside the class has no access, so this alternative would need a different check.

## 6. Checks

All runs used a copy of `IdRef.h` with the changes of section 5, not the repository.

| Configuration | Result |
|---|---|
| current `Id`, `IdColumnTest` | 8 passed, 1 skipped (`splitColumnWithIdRefFunctions`, as expected) |
| current `Id`, `IdRefTest` with two new tests | 9 passed |
| current `Id`, `IdColumnIteratorTest` | 7 passed |
| current `Id`, `IdColumnVectorTest` | 6 passed |
| simulated `SplitLayoutId`, real column classes | `static_assert`s and 5 tests passed |

For the simulation I wrote a class `FakeSplitLayoutId` with public `datatype_` and `payload_`, a few factories, comparisons and `operator<<`, and used it as `Id` in a copy of `IdRef.h`. The checks: `indirectly_readable`, `indirectly_writable`, `random_access_iterator`, `permutable`, `sortable` and `indirectly_unary_invocable` for functions with `IdRef`, `ConstIdRef` and `IdRef::Base`; which types convert to `IdRef` (`Id&` yes, `const Id&`, temporaries and the legacy `ValueId&` no); `for_each`, read, write, compare, assign and `swap` through the reference; and `push_back`, `sort` and `for_each` on `IdColumnVector`.

Other things I noticed:

- A mutable `IdRef` does not convert to a `ConstIdRef`. A function with a parameter `ConstIdRef` can only be used with the const view of a column. D1b added this conversion for the restricted reference.
- `std::vector v(column.begin(), column.end())` takes the value type of the iterator. With a struct as value type (option c) it would not be a vector of `Id`.

## 7. Limits

- Only Apple clang with libc++. For C++17 I only looked at the preprocessed output of `CPP_template`, and I did not try GCC.
- The checks of section 6 used a stand-in class, not the real `SplitLayoutId`.

## 8. Open points

- Check that `IdColumnRangesForEachTest.splitColumnWithIdRefFunctions` really runs (and no longer skips) in `build-split` now that D1b is merged.
- In the backport mode (C++17, range-v3) `ql::ranges::for_each` with an `IdRef` parameter still does not compile on a split column, because range-v3 also calls the function with a temporary `Id`. This was the same before D1.
