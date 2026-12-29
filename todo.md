# CryBlend TODO — Remaining Gaps & Follow-ups

Last updated: 2026-12-28

Remaining gaps identified from the audit comparing CryBlend with
[Pier144/VerseForge](https://github.com/Pier144/VerseForge) (MIT) for Star
Citizen formats, plus pending Blender verification and distribution items.

## Star Citizen Format Gaps (vs. VerseForge)

### High Priority — Sample Verification

- [ ] **Verify `NodeMeshCombo` matrix 1 vs. matrix 2 against real SC `.cga` files**
  - VerseForge (`sc_explorer/ivo.py`) reads the **first** `3×4` matrix
    (record offset `+0`) as the object-space node transform.
  - CryBlend (`cryengine_importer/core/chunks/node_mesh_combo.py` +
    `core/cryengine.py`) currently reads the **second** `3×4` matrix
    (`bone_to_world`, offset `+48`), matching C# `ChunkNodeMeshCombo_900.cs`.
  - Test against a real multi-node Star Citizen `.cga` (e.g., ship or vehicle)
    before switching.
- [ ] **Validate `#ivo` fixes inside Blender 5.x**
  - Run `tests/headless_smoke.py` and interactive imports on real SC `.cga`,
    `.cgf`, `.chr`, `.skin`, `.caf`, and `.dba` samples to confirm `UVMap2`
    (`0x38A581FE`), restored normals (`0x9CF3F615`), `vertex_base` rebasing,
    `scaling_bounding_box` vs. `bounding_box` dequantization, and `#caf`/`#dba`
    (`0x40`/`0x41`/`0x42`, `0x80`/`0x82`, `0xC1`/`0xC2`) playback.
- [ ] **Check `.skin` / `.chr` SNORM16 dequantization**
  - CryBlend currently skips SNORM16 bbox dequantization when the filename
    suffix is `.skin` or `.chr` (`core/mesh_builder.py`). VerseForge
    dequantizes them with the first bounding box (`bmin`/`bmax`, offset `+24`).
    Confirm against real SC character/armor samples.

### Medium Priority — Geometry, Archives & Textures

- [ ] **LOD node borrowing (`_lod0_nodes`)**
  - When a `_lod1+` `.cgf`/`.cga` lacks a `NodeMeshCombo` chunk, borrow the
    node table from its matching LOD0 file (as VerseForge does in
    `sc_explorer/model.py::_lod0_nodes`) and decode SNORM16 positions in node
    space (`scaling_bounding_box`).
- [ ] **Optional `Data.p4k` streaming adapter (`P4kFileSystem`)**
  - Implement an optional `IPackFileSystem` backend for Star Citizen
    `Data.p4k` (ZIP64 central directory + `zstandard` decompression +
    AES-CBC decryption, per VerseForge `sc_explorer/p4k.py`).
  - Keep `zstandard` and `pycryptodome` as lazy/optional imports so non-SC
    users and CI have zero extra dependencies.
- [ ] **`_ddna` separate gloss alpha sidecars (`.dds.a` + `.dds.1a..Na`)**
  - Star Citizen stores the gloss alpha channel of `_ddna` normal maps in
    separate `<name>.dds.a` + `<name>.dds.<n>a` files whose header may omit
    the 4-byte `DDS ` magic (see VerseForge `sc_explorer/textures.py`).
- [ ] **Star Citizen `.mtl` shader & layer support**
  - Parse `<MatLayers/Layer>` entries (`Path`, `TintColor`, `PaletteTint`,
    `GlossMult`, `UVTiling`) used by `HardSurface` and `LayerBlend`.
  - Handle Star Citizen material classes / flags: `DAMAGE_LAYER` internal hull
    damage meshes, `DisplayScreen`/`UIPlane` shaders, `MeshDecal`/`Decal` +
    `%STENCIL_MAP`, `$RenderToTexture` placeholders, and POM decals
    (`%PARALLAX_OCCLUSION_MAPPING`, `%DISPLACEMENT_MAPPING`).
  - Recognize mid-stem texture suffixes (`_ddna_`, `_ddn_`, `_spec_`) in
    `materials/material.py` in addition to end-of-stem suffixes.
  - Recognize `LayerBlend` `_hal` maps (`TexSlot13`: G = AO, B = brightness).
- [ ] **Wire ambient occlusion (`_ao` / `occlusion`) textures in Blender**
  - `materials/material.py` already classifies `_ao` as `occlusion`, but
    `blender/material_builder.py` leaves the slot unwired.
- [ ] **Check `ChunkCompiledBones_Ivo` / `CompiledPhysicalBonesIvo`**
  - Verify `0x90C687DC` and `0x90C66666` once real Star Citizen `.chr`
    fixtures are available.

### Lower Priority — Animation & SC-Specific Databases

- [ ] **Unknown `#caf`/`#dba` rotation compression format `0x83`**
  - Seen in some SC character clips; currently skipped per-track without
    failing the clip. Decode if a sample and specification become available.
- [ ] **Surface pose/additive flags for IVO clips in UI**
  - `ChunkIvoAnimInfo901.is_pose` and `is_additive` are now parsed; verify
    panel labeling and playback gating match classic CryEngine clips.
- [ ] **BC5 / uncompressed DDS header variants**
  - Review `io/dds.py` for uncompressed `R8G8`, `RGBA8`, `BGRA8`, `R8`, and
    legacy 24/32-bit RGB DDS headers used by SC stencil atlases and camo masks.
- [ ] **Out of scope unless opted in later**
  - `Game2.dcb` (DataCore) tint palettes / item names, `.adb` Mannequin action
    naming, `.socpak` ship interior containers, and `CryEngine` terrain export.

## General Addon Follow-ups

- [ ] **Rebuild & validate in Blender 5.x** using `scripts/distribute.ps1`
  once on a Blender-equipped machine (including `blender --command extension validate`).
- [ ] **Browse Pack UI panel** inside Blender backed by existing
  `cryengine_importer/pak_browser.py`.
- [ ] **Staged import progress / responsiveness** for large ships and folders.
- [ ] **Publish extension** to <https://extensions.blender.org/submit/>.
- [ ] **Unify release tag format** — `.github/workflows/release.yml` watches
  `v*` tags, while historical releases use bare semver tags (`0.1.0`–`0.1.7`).
