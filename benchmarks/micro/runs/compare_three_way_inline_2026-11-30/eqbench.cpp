// Equality of Ids and of `ad_utility::tie` of triples. 60M comparisons per
// measurement, best of 5 runs in the same process.
#include <array>
#include <chrono>
#include <cstdio>
#include <random>
#include <vector>

#include "global/Id.h"
#include "util/Tie.h"

using Triple = std::array<Id, 3>;
using Pairs = std::vector<std::pair<Triple, Triple>>;
constexpr size_t total = 60'000'000;

Id randomId(std::mt19937_64& gen) {
  std::uniform_int_distribution<uint64_t> value(0, 1'000'000);
  uint64_t v = value(gen);
  return v % 4 == 0 ? Id::makeFromInt(static_cast<int64_t>(v))
                    : Id::makeFromVocabIndex(VocabIndex::make(v));
}

// Mode 0: like the benchmark (element 0 always equal, then periodic).
// Mode 1: random which element differs (unpredictable).
Pairs makePairs(size_t n, std::mt19937_64& gen, int mode) {
  Pairs pairs;
  pairs.reserve(n);
  std::uniform_int_distribution<int> which(0, 3);
  for (size_t i = 0; i < n; ++i) {
    Triple a{randomId(gen), randomId(gen), randomId(gen)};
    Triple b = a;
    int w = mode == 0 ? static_cast<int>(i % 3) : which(gen);
    if (w == 1) b[2] = randomId(gen);
    else if (w == 2) b[1] = randomId(gen);
    else if (w == 3) b[0] = randomId(gen);
    pairs.emplace_back(a, b);
  }
  return pairs;
}

__attribute__((noinline)) size_t plainEqual(const Pairs& p) {
  size_t c = 0;
  for (const auto& [a, b] : p) c += a[2] == b[2];
  return c;
}
__attribute__((noinline)) size_t tieEqual(const Pairs& p) {
  size_t c = 0;
  for (const auto& [a, b] : p)
    c += ad_utility::tie(a[0], a[1], a[2]) == ad_utility::tie(b[0], b[1], b[2]);
  return c;
}
__attribute__((noinline)) size_t tieLess(const Pairs& p) {
  size_t c = 0;
  for (const auto& [a, b] : p)
    c += ad_utility::tie(a[0], a[1], a[2]) < ad_utility::tie(b[0], b[1], b[2]);
  return c;
}

__attribute__((noinline)) size_t stdTieLess(const Pairs& p) {
  size_t c = 0;
  for (const auto& [a, b] : p)
    c += std::tie(a[0], a[1], a[2]) < std::tie(b[0], b[1], b[2]);
  return c;
}

template <typename F>
double best(const Pairs& p, F f) {
  double bestMs = 1e18;
  size_t sink = 0;
  for (int r = 0; r < 5; ++r) {
    auto s = std::chrono::steady_clock::now();
    for (size_t k = 0; k < total / p.size(); ++k) sink += f(p);
    auto e = std::chrono::steady_clock::now();
    bestMs = std::min(bestMs, std::chrono::duration<double, std::milli>(e - s).count());
  }
  std::fprintf(stderr, "%zu\n", sink);
  return bestMs;
}

int main() {
  std::mt19937_64 gen{42};
  for (int mode : {0, 1}) {
    for (size_t n : {50'000UL, 2'000'000UL, 20'000'000UL}) {
      auto p = makePairs(n, gen, mode);
      std::printf("%d %zu %.1f %.1f %.1f %.1f\n", mode, n, best(p, plainEqual), best(p, tieEqual), best(p, tieLess), best(p, stdTieLess));
    }
  }
}
