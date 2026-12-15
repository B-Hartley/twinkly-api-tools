# Publishing Twinkly Area Manager

1. Update the integration manifest and installation instructions. Merge the reviewed changes after CI passes. Record the full commit SHA on `main`.
2. Create a **draft** GitHub release for that commit and the matching `vX.Y.Z` tag. Include compatibility notes, installation steps and test results. Leave both asset slots empty.
3. Push the matching tag to the repository. The **Package Area Manager** workflow checks that the tag matches the manifest, archives the integration from Git and attaches the ZIP and its SHA-256 checksum to the draft.
4. Check that both files are present, verify the checksum and test the archive before publishing. Confirm the public tag points at the reviewed commit.

For example, with `version` set to the manifest version and `commit` set to the reviewed SHA, run these commands from the repository root.

```bash
gh release create "v$version" --draft --target "$commit" --title "Twinkly Area Manager v$version" --notes-file release-notes.md
git push origin "$commit:refs/tags/v$version"
```

The workflow only uploads to an existing release. It never replaces assets or publishes the draft. If upload fails, check the draft, tag, manifest version and workflow log before retrying on the same tag. For a partial upload, inspect the existing asset and attach only the missing file from the same build.
