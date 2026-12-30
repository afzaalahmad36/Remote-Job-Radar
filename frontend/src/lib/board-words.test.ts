import { describe, expect, it } from "vitest";

import { boardWords, editedWords, parseWords } from "./board-words";

describe("parseWords", () => {
  it.each([
    ["", []],
    [" , ,", []],
    ["engineer", ["engineer"]],
    [" full   stack , C++,Zürich", ["full stack", "C++", "Zürich"]],
  ])("reads %j", (typed, words) => {
    expect(parseWords(typed)).toEqual(words);
  });

  it("refuses what the API would refuse", () => {
    expect(parseWords("a".repeat(50))).not.toBeNull();
    expect(parseWords("a".repeat(51))).toBeNull();
    expect(parseWords(Array(20).fill("a").join(","))).toHaveLength(20);
    expect(parseWords(Array(21).fill("a").join(","))).toBeNull();
    expect(parseWords("engineer, ++")).toBeNull(); // no letter or digit: it could never match
  });
});

it("keeps a list nobody touched, also an entry with a comma saved through the API", () => {
  expect(editedWords("Austin, TX", ["Austin, TX"])).toEqual(["Austin, TX"]);
  expect(editedWords("Austin, TX, Boston", ["Austin, TX"])).toEqual(["Austin", "TX", "Boston"]);
});

it("reads the stored words, whatever the config holds", () => {
  expect(boardWords({ config: { title_words: ["a", 1, null] } }, "title_words")).toEqual(["a"]);
  expect(boardWords({ config: { title_words: "a" } }, "title_words")).toEqual([]);
  expect(boardWords({ config: {} }, "location_words")).toEqual([]);
});
