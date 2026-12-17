# Spotlight and the `.noindex` log directory: findings

A hand test for goodall-5300 ("Why does Spotlight list files in a .noindex
log directory on macOS 26.6.2, and can onboarding exclude it?"), run on
2026-12-17 on macOS 26.6.2 (build 25G83), in an ordinary development
account, without `sudo`, and without changing Spotlight's settings.

## Short answer

The `.noindex` name works. Spotlight does not index anything inside a
folder whose name ends in `.noindex`. The warning in the first real eval
account came from `goodall doctor`'s own query, which gives the opposite
answer to the one intended: `mdfind -onlyin <folder> "kMDItemFSName == '*'"`
prints nothing for a folder Spotlight has indexed, and lists every file in a
folder it has not indexed.

## What was tested

Each case was a fresh folder under a scratch folder in the home folder,
holding one text file whose name and contents carried a made-up marker.
Spotlight indexed the control within seconds; the searches ran after a
further 20 seconds and again a few minutes later, with the same results.
"Index" below means a search that only Spotlight's index can answer: the
marker as a plain query, with and without `-onlyin`, and
`kMDItemDisplayName == '*'`. "Doctor's query" is exactly what
`goodall doctor` runs, with `-onlyin` set to the case's folder.

| Case | In the index? | Doctor's query |
| --- | --- | --- |
| 1. Plain folder (control) | Yes | Nothing (passes) |
| 2. `x.noindex/file` | No | Lists the file (warns) |
| 3a. `a.noindex/b/file`, nested | No | Lists the file (warns) |
| 3b. File indexed in a plain folder, folder then renamed to `.noindex` | No, dropped at once | Lists the file (warns) |
| 3c. Folder renamed to `.noindex`, file added afterward | No | not run |
| 3d. Indexed file moved into a `.noindex` folder | No, dropped at once | not run |
| 4a. Plain folder with an empty `.metadata_never_index` | Yes | Nothing |
| 4b. Plain folder with `.metadata_never_index_unless_rootfs` | Yes | not run |
| 5a. File with the `com_apple_backup_excludeItem` extended attribute | Yes | not run |
| 5b. Folder with that attribute | Yes | not run |
| 5c. Folder whose name starts with a dot | No | not run |
| 5d. Folder hidden with `chflags hidden` | Yes | not run |
| 5e. `.noindex` folder that also holds `.metadata_never_index` | No | not run |

Further queries with `-onlyin` on the plain folder and on the `.noindex`
folder show where the inversion comes from:

| Query | Plain folder | `.noindex` folder |
| --- | --- | --- |
| `kMDItemFSName == '*'` (doctor's) | 0 | 1 |
| `kMDItemFSName == '*<marker>*'` | 1 | 1 |
| `kMDItemDisplayName == '*'` | 1 | 0 |
| `kMDItemContentTypeTree == 'public.item'` | 1 | 0 |
| `kMDItemFSSize >= 0` | 1 | 0 |
| the marker as a plain query | 1 | 0 |

When the `-onlyin` folder is outside the index, a query on
`kMDItemFSName` is answered by reading the folder itself, as Finder's search
does in a folder Spotlight skips, so it finds files that are not indexed.
Inside the index, `kMDItemFSName == '*'` alone matches nothing. Queries on
any other attribute read only the index.

## Other mechanisms

- `.metadata_never_index` (and the `_unless_rootfs` variant) no longer
  keeps a folder out on this macOS.
- `mdutil` works on whole volumes only (`man mdutil`), so it cannot exclude
  one folder, and changing a volume is not goodall's to do.
- The Time Machine exclusion attribute and `chflags hidden` do not affect
  Spotlight. A name starting with a dot does, but `.noindex` already works.
- Spotlight's Search Privacy list in System Settings was not tested here.

Only `mdfind` was tested. The Spotlight window in the menu bar may also show
results that do not come from this index (recent items, suggestions), so a
person's own search was not checked; `mdfind` with an index-only query
reflects what the index holds.

## Recommendation (for the owner to approve)

1. Keep ADR 0019's `.noindex` name; onboarding needs no new mechanism.
2. Change the doctor check's query to one that only the index answers, such
   as `kMDItemDisplayName == '*'`, and add a test that it is not
   `kMDItemFSName`. With today's query the check warns on every correctly
   named log directory that holds a file, and passes a folder Spotlight has
   indexed.
3. Once that lands, drop "Not yet confirmed" from the Spotlight item in
   [setup-by-hand.md](setup-by-hand.md), and tell the owner that the
   warning seen in the first real eval account was a false alarm. The words a
   person sees wait for the owner.
