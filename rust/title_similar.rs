//! Optional Rust acceleration for `_title_similar` in gates/tree_entropy.py.
//!
//! G8_TREE_ENTROPY's scan_duplicate check compares every pair inside a title
//! bucket with `difflib.SequenceMatcher(None, a, b).ratio() >= threshold`; on a
//! manifest whose titles share a prefix (dated file names) that one call is
//! ~97% of the check-tree run time. This is a std-only port of CPython 3.12
//! difflib's `SequenceMatcher.ratio()` with isjunk=None and autojunk=True:
//! the same Gestalt matching, the same popular-character purge for a second
//! string of 200+ code points, the same `2.0 * matches / (len(a) + len(b))`.
//!
//! It is a cdylib called through ctypes. When the library is not built,
//! tree_entropy.py falls back to difflib itself and results are unchanged.
//!
//! Build: rustc --edition=2021 -O --crate-type cdylib rust/title_similar.rs \
//!            -o rust/libcode_rigor_title_similar.so

use std::collections::HashMap;
use std::os::raw::c_int;

/// Longest matching block in a[alo:ahi] and b[blo:bhi] (difflib.find_longest_match, isjunk=None).
fn find_longest_match(
    a: &[char],
    b: &[char],
    b2j: &HashMap<char, Vec<usize>>,
    alo: usize,
    ahi: usize,
    blo: usize,
    bhi: usize,
) -> (usize, usize, usize) {
    let lb = b.len();
    let mut j2len = vec![0usize; lb + 1];
    let mut cur = vec![0usize; lb + 1];
    let mut prev_touched: Vec<usize> = Vec::new();
    let mut besti = alo;
    let mut bestj = blo;
    let mut bestsize = 0usize;
    for i in alo..ahi {
        let mut touched: Vec<usize> = Vec::new();
        if let Some(js) = b2j.get(&a[i]) {
            for &j in js {
                if j < blo {
                    continue;
                }
                if j >= bhi {
                    break;
                }
                let k = if j == 0 { 1 } else { j2len[j - 1] + 1 };
                cur[j] = k;
                touched.push(j);
                if k > bestsize {
                    besti = i + 1 - k;
                    bestj = j + 1 - k;
                    bestsize = k;
                }
            }
        }
        std::mem::swap(&mut j2len, &mut cur);
        for j in prev_touched.drain(..) {
            cur[j] = 0;
        }
        prev_touched = touched;
    }
    // Extend the best block by the popular characters autojunk removed from b2j.
    while besti > alo && bestj > blo && a[besti - 1] == b[bestj - 1] {
        besti -= 1;
        bestj -= 1;
        bestsize += 1;
    }
    while besti + bestsize < ahi && bestj + bestsize < bhi && a[besti + bestsize] == b[bestj + bestsize] {
        bestsize += 1;
    }
    (besti, bestj, bestsize)
}

/// difflib.get_matching_blocks with isjunk=None: sorted, adjacent blocks collapsed.
fn matching_blocks(a: &[char], b: &[char], b2j: &HashMap<char, Vec<usize>>) -> Vec<(usize, usize, usize)> {
    let mut queue = vec![(0usize, a.len(), 0usize, b.len())];
    let mut blocks: Vec<(usize, usize, usize)> = Vec::new();
    while let Some((alo, ahi, blo, bhi)) = queue.pop() {
        let (i, j, k) = find_longest_match(a, b, b2j, alo, ahi, blo, bhi);
        if k > 0 {
            blocks.push((i, j, k));
            if alo < i && blo < j {
                queue.push((alo, i, blo, j));
            }
            if i + k < ahi && j + k < bhi {
                queue.push((i + k, ahi, j + k, bhi));
            }
        }
    }
    blocks.sort();
    let (mut i1, mut j1, mut k1) = (0usize, 0usize, 0usize);
    let mut non_adjacent: Vec<(usize, usize, usize)> = Vec::new();
    for (i2, j2, k2) in blocks {
        if i1 + k1 == i2 && j1 + k1 == j2 {
            k1 += k2;
        } else {
            if k1 > 0 {
                non_adjacent.push((i1, j1, k1));
            }
            i1 = i2;
            j1 = j2;
            k1 = k2;
        }
    }
    if k1 > 0 {
        non_adjacent.push((i1, j1, k1));
    }
    non_adjacent
}

/// difflib.SequenceMatcher(None, a, b).ratio() with autojunk=True.
fn title_ratio(a: &str, b: &str) -> f64 {
    let a: Vec<char> = a.chars().collect();
    let b: Vec<char> = b.chars().collect();
    let total = a.len() + b.len();
    if total == 0 {
        return 1.0;
    }
    let mut b2j: HashMap<char, Vec<usize>> = HashMap::new();
    for (i, &c) in b.iter().enumerate() {
        b2j.entry(c).or_default().push(i);
    }
    if b.len() >= 200 {
        let ntest = b.len() / 100 + 1;
        b2j.retain(|_, idxs| idxs.len() <= ntest);
    }
    let matches: usize = matching_blocks(&a, &b, &b2j).iter().map(|&(_, _, k)| k).sum();
    2.0 * matches as f64 / total as f64
}

/// 1 when ratio(a, b) >= threshold, 0 otherwise, -1 on invalid UTF-8 (caller falls back).
#[no_mangle]
pub extern "C" fn code_rigor_title_similar(
    a_ptr: *const u8,
    a_len: usize,
    b_ptr: *const u8,
    b_len: usize,
    threshold: f64,
) -> c_int {
    if (a_ptr.is_null() && a_len > 0) || (b_ptr.is_null() && b_len > 0) {
        return -1;
    }
    let a_bytes: &[u8] = if a_len == 0 { &[] } else { unsafe { std::slice::from_raw_parts(a_ptr, a_len) } };
    let b_bytes: &[u8] = if b_len == 0 { &[] } else { unsafe { std::slice::from_raw_parts(b_ptr, b_len) } };
    let (Ok(a), Ok(b)) = (std::str::from_utf8(a_bytes), std::str::from_utf8(b_bytes)) else {
        return -1;
    };
    if title_ratio(a, b) >= threshold {
        1
    } else {
        0
    }
}

#[cfg(test)]
mod tests {
    use super::title_ratio;

    #[test]
    fn matches_difflib_ratio_examples() {
        // Expected values: difflib.SequenceMatcher(None, a, b).ratio() (CPython 3.12).
        assert!((title_ratio("abcd", "abcd") - 1.0).abs() < 1e-15);
        assert!((title_ratio("abc", "xyz") - 0.0).abs() < 1e-15);
        assert!((title_ratio(" abcd", "abcd abcd") - 0.7142857142857143).abs() < 1e-15);
        assert!((title_ratio("20261230문항문제", "20261230문항해설") - 0.8333333333333334).abs() < 1e-15);
        assert!((title_ratio("abxcd", "abcd") - 0.8888888888888888).abs() < 1e-15);
    }

    #[test]
    fn autojunk_purges_popular_characters_for_long_b() {
        let b = "a".repeat(200);
        // b2j drops 'a' (210 > ntest=3), then the extension loops recover the full run.
        assert!((title_ratio(&b, &b) - 1.0).abs() < 1e-15);
        let a = format!("{}b", "a".repeat(199));
        assert!((title_ratio(&a, &b) - 0.995).abs() < 1e-15);
    }
}
