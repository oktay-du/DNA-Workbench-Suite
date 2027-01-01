# DNA 2.1.10 · Feature inventory

Generated from source declarations. Availability, permissions and hardware are checked at runtime.
Native dialogs are curated where listed. Options and aliases can refer to the same feature.

Run from the repository root. Use the JSON export for input schemas, annotations and optional MCP namespaces.

```text
python scripts/Build-FeatureInventory.py --json
python scripts/Build-FeatureInventory.py --search ui-back
python DNA_Software/Launcher/dna_cli.py schema ui-back
```

## Commands

Append the CLI column to `python DNA_Software/Launcher/dna_cli.py`. Check the schema before supplying arguments.

| CLI | MCP | Read-only hint | Description |
| --- | --- | --- | --- |
| `call agent.projects` | `dna_agent__projects` | True | Read inspected upstream agent-readiness projects and pinned research commits. |
| `call ai.chat` | `dna_ai__chat` | False | Ask the local evidence-aware assistant. |
| `call ai.install` | `dna_ai__install` | False | Install the pinned optional local model and runtime. |
| `call ai.local_prompt` | `dna_ai__local_prompt` | False | Send only the provided text to the operator-configured local model. No profile lookup, tools or memory. |
| `call ai.memory.delete` | `dna_ai__memory__delete` | False | Delete one explicitly named saved entry from its owning profile. |
| `call ai.memory.list` | `dna_ai__memory__list` | True | List explicitly saved local entries for one profile. |
| `call ai.memory.save` | `dna_ai__memory__save` | False | Save or edit a note or an unconfirmed exchange for one profile. |
| `call ai.report_stream` | `dna_ai__report_stream` | True | Stream an unconfirmed local guess grounded in one profile's cached report metadata. Uses the local model when installed; otherwise falls back to the deterministic test adapter. The adapter cannot run commands. |
| `call ai.status` | `dna_ai__status` | True | Read optional local model installation/runtime status. |
| `call ai.stop` | `dna_ai__stop` | False | Unload the owned local model runtime. |
| `call app.donation` | `dna_app__donation` | True | Return the public optional donation URL; does not open a browser or authorize a transaction. |
| `call app.info` | `dna_app__info` | True | Author OD, license and optional donation address. Does not submit payments. |
| `call app.license_inventory` | `dna_app__license_inventory` | True | Read the upstream-declared runtime/optional/development dependency license inventory. |
| `call app.notices` | `dna_app__notices` | True | Read AI assistance, privacy, research-use and license notices. |
| `call app.repair_runtime` | `dna_app__repair_runtime` | False | Apply one version-bound local security recipe, preserving the vendor archive. Downloads pinned public libraries when needed. |
| `call app.runtime_security` | `dna_app__runtime_security` | True | Read local managed-tool security repair status; no profile or reference reads. |
| `call app.support` | `dna_app__support` | True | Return a voluntary support or explicitly labelled affiliate link. No registration or payment is submitted. |
| `call app.update.check` | `dna_app__update__check` | False | Check the configured release channel for a verified launcher update. |
| `call app.update.install` | `dna_app__update__install` | False | Install the explicitly confirmed launcher version previously found on the selected channel. |
| `call app.update.status` | `dna_app__update__status` | True | Read the installed Windows launcher version and update progress. |
| `call app.versions` | `dna_app__versions` | True | Pinned software, reference/model snapshots and installed distribution metadata; no DNA or account paths. |
| `call assets.catalog` | `dna_assets__catalog` | True | List known optional tools/datasets and license conditions without installing. |
| `call assets.download` | `dna_assets__download` | False | Download one registered optional asset after rights review. Files without a pinned SHA-256 are staged for review. |
| `call assets.import` | `dna_assets__import` | False | Explicitly stage a locally obtained optional asset after rights review; never executes or marks it installed. |
| `call assets.plan` | `dna_assets__plan` | True | Show predetermined cache/install paths, checksums and license review for one known optional asset. |
| `call assist.plan` | `dna_assist__plan` | True | Prepare a local source-aware PDF/DNA workflow plan, with reused results and missing requirements. Does not start tools or contact an API. |
| `capabilities` | `capabilities` | True | Describe this app and available control actions without starting services. |
| `call cloud.capabilities` | `dna_cloud__capabilities` | True | AI-assisted PDF/DNA orchestration boundaries and supported provider adapters. |
| `call cloud.job` | `dna_cloud__job` | True | Read the result of a reviewed cloud request. |
| `call cloud.jobs` | `dna_cloud__jobs` | True | List retained cloud jobs across all profiles, including interrupted requests. No external requests. |
| `call cloud.prepare` | `dna_cloud__prepare` | False | Create an exact outbound text preview and expiring one-use review token. No external request. |
| `call cloud.settings` | `dna_cloud__settings` | False | Configure optional API AI. Enter secrets through the local GUI, never command-line arguments. Off by default. |
| `call cloud.status` | `dna_cloud__status` | True | API configuration and credential presence only; never returns a key. |
| `call cloud.submit` | `dna_cloud__submit` | False | One billable external API request after explicit review. No model-issued tool execution. |
| `call dependency.install` | `dna_dependency__install` | False | Install one declared optional tool using its existing pinned recipe; returns a background job. |
| `call dependency.status` | `dna_dependency__status` | True | Read required tool versions and readiness without starting services. |
| `call family.bind` | `dna_family__bind` | False | Bind a hypothetical profile to an existing measured-source profile. |
| `call family.calculate` | `dna_family__calculate` | True | Calculate explicit single-position Mendelian genotype possibilities. |
| `call family.hypothesis` | `dna_family__hypothesis` | False | Create an explicitly hypothetical/empty profile. |
| `call family.import_king` | `dna_family__import_king` | False | Import a KING result with explicit sample-to-profile mapping. |
| `call family.lines` | `dna_family__lines` | True | Read the documented maternal and paternal profile paths. |
| `call family.link` | `dna_family__link` | False | Document a family relationship without claiming genetic confirmation. |
| `call family.read` | `dna_family__read` | True | Read the documented local family graph and DNA evidence summaries. |
| `call family.route` | `dna_family__route` | False | Document a relationship through explicit intermediate profiles. |
| `call family.unlink` | `dna_family__unlink` | False | Remove an explicitly selected documented relationship. |
| `call family.verify` | `dna_family__verify` | True | Read evidence for documented family relationships. |
| `call feedback.draft` | `dna_feedback__draft` | True | Prepare a local bug/improvement draft with optional privacy-filtered diagnostics. Never submits to GitHub. |
| `call heritage.art.preview` | `dna_heritage__art__preview` | True | Read a validated profile artwork or bundled slot image as a data URI; no external upload. |
| `call heritage.art.prompt` | `dna_heritage__art__prompt` | False | Save an editable prompt draft for a known profile illustration slot. |
| `call heritage.art.prompts` | `dna_heritage__art__prompts` | False | Save a local prompt pack without names, genotype or health values. |
| `call heritage.art.slots` | `dna_heritage__art__slots` | True | Missing/completed illustration slots and privacy-preserving prompts for the active profile. |
| `call heritage.art.upload` | `dna_heritage__art__upload` | False | Attach a validated local PNG/JPEG to one story slot; preserve originals and older versions. |
| `call heritage.atlas` | `dna_heritage__atlas` | True | Country/continent and historical visual library; cultural context, never personal inference. |
| `call heritage.map` | `dna_heritage__map` | True | Public country or continent outline from Natural Earth. |
| `call inheritance.read` | `dna_inheritance__read` | True | Read bounded measured-trio evidence and its current source status; no copied parental genotype. |
| `call intake.accept` | `dna_intake__accept` | False | Explicitly confirm checked per-file profile/provider assignments, Move or Copy, then optionally run compatible tools sequentially. |
| `call intake.assign` | `dna_intake__assign` | False | Explicitly change an unregistered file destination during review and compare it with that profile; never an identity proof. |
| `call intake.cancel` | `dna_intake__cancel` | False | Request cancellation of the selected batch. |
| `call intake.list` | `dna_intake__list` | True | List explicit batch jobs of the selected profile; never scan external downloads. |
| `call intake.read` | `dna_intake__read` | True | Read per-file detection, batch progress, assignments and routed tool outcomes. |
| `call intake.start` | `dna_intake__start` | False | Check all explicitly selected files/folders plus registered profile sources in one batch. No archive discovery or file movement. |
| `call job.cancel` | `dna_job__cancel` | False | Request cancellation of a running or explicitly queued job. |
| `call job.list` | `dna_job__list` | True | List local jobs for a profile. |
| `call job.list_all` | `dna_job__list_all` | True | List jobs across all profiles with owner, activity and measured progress when available. Profile switches never cancel jobs. |
| `call job.read` | `dna_job__read` | True | Read job status, bounded logs and command plan. |
| `call menu.agents` | `dna_menu__agents` | False | Open the agents menu. |
| `call menu.ai` | `dna_menu__ai` | False | Open the ai menu. |
| `call menu.ancestry` | `dna_menu__ancestry` | False | Open the ancestry menu. |
| `call menu.artwork` | `dna_menu__artwork` | False | Open the artwork menu. |
| `call menu.creative` | `dna_menu__creative` | False | Open the creative menu. |
| `call menu.dashboard` | `dna_menu__dashboard` | False | Open the dashboard menu. |
| `call menu.donations` | `dna_menu__donations` | False | Open the donations menu. |
| `call menu.family` | `dna_menu__family` | False | Open the family menu. |
| `call menu.feedback` | `dna_menu__feedback` | False | Open the feedback menu. |
| `call menu.file-manager` | `dna_menu__file_manager` | False | Open the file-manager menu. |
| `call menu.findings` | `dna_menu__findings` | False | Open the findings menu. |
| `call menu.genocat` | `dna_menu__genocat` | False | Open the genocat menu. |
| `call menu.health` | `dna_menu__health` | False | Open the health menu. |
| `call menu.import` | `dna_menu__import` | False | Open the import menu. |
| `call menu.intake` | `dna_menu__intake` | False | Open the intake menu. |
| `call menu.jobs` | `dna_menu__jobs` | False | Open the jobs menu. |
| `call menu.matching` | `dna_menu__matching` | False | Open the matching menu. |
| `call menu.notices` | `dna_menu__notices` | False | Open the notices menu. |
| `call menu.optional-assets` | `dna_menu__optional_assets` | False | Open the optional-assets menu. |
| `call menu.plugins` | `dna_menu__plugins` | False | Open the plugins menu. |
| `call menu.profile` | `dna_menu__profile` | False | Open the profile menu. |
| `call menu.quality` | `dna_menu__quality` | False | Open the quality menu. |
| `call menu.reports` | `dna_menu__reports` | False | Open the reports menu. |
| `call menu.samples` | `dna_menu__samples` | False | Open the samples menu. |
| `call menu.sequences` | `dna_menu__sequences` | False | Open the sequences menu. |
| `call menu.settings` | `dna_menu__settings` | False | Open the settings menu. |
| `call menu.sources` | `dna_menu__sources` | False | Open the sources menu. |
| `call menu.tools` | `dna_menu__tools` | False | Open the tools menu. |
| `call menu.variants` | `dna_menu__variants` | False | Open the variants menu. |
| `call menu.versions` | `dna_menu__versions` | False | Open the versions menu. |
| `call menu.workflows` | `dna_menu__workflows` | False | Open the workflows menu. |
| `model-answer` | `model_answer` | True | Answer an explicit text prompt on the configured local model. |
| `model-list` | `model_list` | True | List models advertised by the configured local inference server. |
| `model-summary` | `model_summary` | True | Summarize explicit text on the configured local model. |
| `call plugin.jobs` | `dna_plugin__jobs` | True | Read plugin installation/research jobs. |
| `call plugin.list` | `dna_plugin__list` | True | Read curated plugin versions, sources and job state. |
| `call plugin.submit` | `dna_plugin__submit` | False | Request an existing curated install, probe, source or update action. Does not accept arbitrary URLs or shell commands. |
| `call profile.collections` | `dna_profile__collections` | True | Read incomplete read pairs, formats and independent reference-build states. No analysis or automatic renewal. |
| `call profile.create` | `dna_profile__create` | False | Create a local person profile. |
| `call profile.documents` | `dna_profile__documents` | True | List saved reports, extraction status, topics and self-reported facts. |
| `call profile.documents.import` | `dna_profile__documents__import` | False | Save selected report files and extract page-cited text in a profile-owned background job. |
| `call profile.documents.process` | `dna_profile__documents__process` | False | Locally OCR and translate a saved report to English and German. Original and unreviewed machine outputs remain separate. |
| `call profile.documents.reindex` | `dna_profile__documents__reindex` | False | Re-extract one saved document without accepting its claims as clinical truth. |
| `call profile.documents.search` | `dna_profile__documents__search` | True | Retrieve cited report and analysis passages for one selected profile. |
| `call profile.export` | `dna_profile__export` | False | Create a checksummed complete profile-folder backup, without shared tool/reference installations. |
| `call profile.facts.add` | `dna_profile__facts__add` | False | Add an attributed self-report. Does not overwrite extracted or computed evidence. |
| `call profile.files` | `dna_profile__files` | True | List profile datasets, documents, tool runs and artifacts with unique-byte totals and provenance. |
| `call profile.files.apply` | `dna_profile__files__apply` | False | Apply a reviewed file-operation token in a background job. No arbitrary path deletion. |
| `call profile.files.export_paths` | `dna_profile__files__export_paths` | True | Resolve selected profile entries to source/result files for the existing export workflow. |
| `call profile.files.preview` | `dna_profile__files__preview` | False | Preview a profile-scoped rename, replacement or reversible multi-delete. Returns a short-lived confirmation token. |
| `call profile.files.restore` | `dna_profile__files__restore` | False | Restore a reversible trash operation without overwriting occupied paths. |
| `call profile.import` | `dna_profile__import` | False | Restore only after a fresh import check. Matching UUID requires explicit replace=true and a pre-import backup. |
| `call profile.import.check` | `dna_profile__import__check` | False | Hash-check a profile backup folder, match permanent UUID and preview existing/newer/conflicting data. |
| `call profile.photo` | `dna_profile__photo` | False | Set a local PNG/JPEG profile photograph, maximum 3 MB. No upload to an external service. |
| `call profile.read` | `dna_profile__read` | True | Read personal details separately from computed DNA evidence. |
| `call profile.renew` | `dna_profile__renew` | False | Explicitly enqueue Best Selection renewal. Imports never run this automatically. |
| `call profile.results.index` | `dna_profile__results__index` | False | Index bounded text/PDF artifacts from completed profile analysis jobs for local retrieval. |
| `call profile.results.publish` | `dna_profile__results__publish` | False | Create and index research PDFs for completed local analyses. Original artifacts remain available. |
| `call profile.save` | `dna_profile__save` | False | Edit personal details without replacing DNA evidence or family links. |
| `call release.verify` | `dna_release__verify` | True | Compare own code/EXE with unsigned local release checksums. Not a publisher signature. |
| `call reports.ask` | `dna_reports__ask` | True | Answer from cached local report metadata and cite the profile's completed jobs. Does not call a model or make a diagnosis. |
| `call reports.metadata` | `dna_reports__metadata` | True | Read completed local-analysis report metadata for one profile. Uses the Rust reader when it matches the Python fallback. |
| `call reports.search` | `dna_reports__search` | True | Profile-scoped full-text search over indexed local report metadata. Never returns hits from another profile. |
| `call research.analysis` | `dna_research__analysis` | True | Local genealogy research: analysis. Input evidence is not a commercial global match database. |
| `call research.analysis-saved` | `dna_research__analysis_saved` | True | Local genealogy research: analysis-saved. Input evidence is not a commercial global match database. |
| `call research.dashboard` | `dna_research__dashboard` | True | Local genealogy research: dashboard. Input evidence is not a commercial global match database. |
| `call research.gedcom-export` | `dna_research__gedcom_export` | True | Local genealogy research: gedcom-export. Input evidence is not a commercial global match database. |
| `call research.gedcom-import` | `dna_research__gedcom_import` | False | Local genealogy research: gedcom-import. Input evidence is not a commercial global match database. |
| `call research.gedcom-index` | `dna_research__gedcom_index` | True | Local genealogy research: gedcom-index. Input evidence is not a commercial global match database. |
| `call research.hapibd-import` | `dna_research__hapibd_import` | False | Local genealogy research: hapibd-import. Input evidence is not a commercial global match database. |
| `call research.mrca` | `dna_research__mrca` | True | Local genealogy research: mrca. Input evidence is not a commercial global match database. |
| `call research.project` | `dna_research__project` | False | Local genealogy research: project. Input evidence is not a commercial global match database. |
| `call research.projects` | `dna_research__projects` | True | Read the reviewed research-project architecture and integration catalog. |
| `call research.raw-matrix` | `dna_research__raw_matrix` | True | Local genealogy research: raw-matrix. Input evidence is not a commercial global match database. |
| `call research.roh-import` | `dna_research__roh_import` | False | Local genealogy research: roh-import. Input evidence is not a commercial global match database. |
| `call research.segments-import` | `dna_research__segments_import` | False | Local genealogy research: segments-import. Input evidence is not a commercial global match database. |
| `call research.sources-manifest` | `dna_research__sources_manifest` | True | Local genealogy research: sources-manifest. Input evidence is not a commercial global match database. |
| `call research.untransmitted` | `dna_research__untransmitted` | True | Local genealogy research: untransmitted. Input evidence is not a commercial global match database. |
| `call research.view.ancestry` | `dna_research__view__ancestry` | False | View ancestry results — Show existing model estimates. Provider-Oracle coefficients and references are not invented. |
| `call research.view.ancient` | `dna_research__view__ancient` | False | Explore ancient references — Open ADMIXTOOLS/AADR workflow. Similarity to old samples does not prove direct ancestry. |
| `call research.view.autosomal` | `dna_research__view__autosomal` | False | Autosomal cM matrix — Pairwise cM totals from non-overlapping imported segments; unknown values remain empty. |
| `call research.view.browser2d` | `dna_research__view__browser2d` | False | 2D chromosome browser — Display imported segments against reference lengths or observed endpoints. |
| `call research.view.browser3d` | `dna_research__view__browser3d` | False | Spatial segment view — Spatially arranged chromosome bars; no measurement of spatial chromatin structure. |
| `call research.view.clusters` | `dna_research__view__clusters` | False | Match groups — Related components and density of the local match graph. Density is not an endogamy diagnosis. |
| `call research.view.compact` | `dna_research__view__compact` | False | Compact segment map — Compact view of the same segment vouchers, without additional genetic conclusion. |
| `call research.view.dashboard` | `dna_research__view__dashboard` | False | Local data — Profiles, sources, quality evidence, imported segments and research projects. |
| `call research.view.evaluation` | `dna_research__view__evaluation` | False | Kit quality and data scope — View existing file checks, secure QC points and missing data. No universal quality value from the file size. |
| `call research.view.exports` | `dna_research__view__exports` | False | Download lists and CSV — Export tables, receipts and settings displayed. |
| `call research.view.fir` | `dna_research__view__fir` | False | IBD2 / FIR candidates — Overlap of complementary haplotype pairs. Exact cM cuts require a matching genetic map. |
| `call research.view.gedmini` | `dna_research__view__gedmini` | False | Export local family tree — Minimal GEDCOM export of documented mother/father links; no invented parents. |
| `call research.view.gedsearch` | `dna_research__view__gedsearch` | False | Tree and surname search — Search locally imported GEDCOM individuals by name. Originals remain separate. |
| `call research.view.generations` | `dna_research__view__generations` | False | Possible relationship degrees — KING degree classes and documented relationships; no clear generation gap. |
| `call research.view.ibd` | `dna_research__view__ibd` | False | Calculate IBD segments — Open hap-IBD with comparable phased genotypes and genetic map. |
| `call research.view.identical` | `dna_research__view__identical` | False | Identical SNP genotypes — Identical unphased genotypes do not show identical inherited chromosome segments. |
| `call research.view.imports` | `dna_research__view__imports` | False | Segment, ROH and GEDCOM import — CSV, hap-IBD, PLINK-.hom and GEDCOM with expressly chosen person, source and build. |
| `call research.view.kinship` | `dna_research__view__kinship` | False | Relatedness overview — See existing KING evidence and documented family roles together. No automatic unambiguous pedigree reconstruction. |
| `call research.view.lazarus` | `dna_research__view__lazarus` | False | Model missing relatives — Open empty family profiles and the single locus inheritance calculator. Don't reconstruct confirmed complete genomes. |
| `call research.view.lookup` | `dna_research__view__lookup` | False | Local profile and kit search — Only local profiles and records; no online user directory. |
| `call research.view.many` | `dna_research__view__many` | False | Local match list — Sorted matches from imported segments in the local stock. Without segment data, no worldwide matches. |
| `call research.view.mrca` | `dna_research__view__mrca` | False | Documented common ancestors — Seeking common ancestors and pathways in the local family graph or chosen GEDCOM; no DNA evidence. |
| `call research.view.one` | `dna_research__view__one` | False | Compare two profiles — Segment list and cM evidence separate from SNP genotype match. For raw markers, check files first. |
| `call research.view.overlap` | `dna_research__view__overlap` | False | Shared marker positions — Number of shared autosomal SNP test points; fingerprint limit visible. |
| `call research.view.parents` | `dna_research__view__parents` | False | Homozygosity / parental context — View imported ROH sections or prepare ROH workflow. No exact parental kinship can be derived from ROH alone. |
| `call research.view.pca` | `dna_research__view__pca` | False | Prepare ancestry PCA — Prepared common cohort and appropriate reference panel are required. PCA is not an ethnicity percentage calculation. |
| `call research.view.phasing` | `dna_research__view__phasing` | False | Prepare phasing — Open Beagle with appropriate marker panel and genetic map. |
| `call research.view.projects` | `dna_research__view__projects` | False | Ancestor projects — Save profiles and a documented ancestor as a research group with a note. |
| `call research.view.quality` | `dna_research__view__quality` | False | Filtered segment comparison — Own filters for cM, SNP number and existing haplotype data. No replica of the proprietary Q matching model. |
| `call research.view.relationship` | `dna_research__view__relationship` | False | Possible relationships — KING degree classes instead of uncalibrated percentage probabilities. For real relationship posteriors, a validated model is missing. |
| `call research.view.search` | `dna_research__view__search` | False | Segment search — Filter for chromosome and position window, base pairs are not converted to cM without a genetic map. |
| `call research.view.segmentgroups` | `dna_research__view__segmentgroups` | False | Regional segment groups — Divide overlapping segments into regional groups; own disclosed grouping approach. |
| `call research.view.shared` | `dna_research__view__shared` | False | Shared matches — Intersection of the local match neighbors of two profiles. No automatic ancestor confirmation. |
| `call research.view.superkit` | `dna_research__view__superkit` | False | Prepare source consensus — Export a person's source/QC manifesto, not a perfectly declared or artificially replenished master record. |
| `call research.view.triangulation` | `dna_research__view__triangulation` | False | Triangulation candidates — All three pair comparisons must overlap in the same area, and phase consistency is only assessed with corresponding imported data. |
| `call research.view.twin` | `dna_research__view__twin` | False | Non-transmitted alleles — Possible untransferred parent alleles at a QC-occupied autosomal position. No sibling genome. |
| `call research.view.xdna` | `dna_research__view__xdna` | False | X-DNA matrix — Only imported X segments. No application of autosomal kinship thresholds to X DNA. |
| `call research.viewed` | `dna_research__viewed` | False | Local genealogy research: viewed. Input evidence is not a commercial global match database. |
| `call result.lookup` | `dna_result__lookup` | True | Read an exact tool, profile combination, parameters and file-state match. No analysis is started. |
| `call result.preview` | `dna_result__preview` | True | Bounded result preview inside an owned job output folder. |
| `call result.read_text` | `dna_result__read_text` | True | Read at most 128 KiB of a text/JSON/CSV result in a known job output folder. |
| `call sample.create` | `dna_sample__create` | False | Explicitly add four synthetic demo profiles and illustrative reports. Does not replace existing people or infer ancestry/health. |
| `call sample.info` | `dna_sample__info` | True | Read the checksummed public synthetic sample manifest. |
| `call settings.presentation` | `dna_settings__presentation` | True | Read the workspace theme and existing interface languages. |
| `call settings.update` | `dna_settings__update` | False | Change the suite language and appearance. |
| `call source.detect_build` | `dna_source__detect_build` | True | Read bounded file metadata to detect format and reference build. |
| `call source.inspect` | `dna_source__inspect` | False | Start content/QC inspection for selected local files. |
| `call source.suggest` | `dna_source__suggest` | True | Suggest tool-compatible sources from one profile; preserves unknown prerequisites. |
| `call sources.cancel` | `dna_sources__cancel` | False | Request cancellation of a selected-source job. |
| `call sources.groups` | `dna_sources__groups` | True | List source-provider/version groups of a profile for a specific tool. |
| `call sources.preview` | `dna_sources__preview` | True | Check selected source IDs for one typed tool without execution. |
| `call sources.run` | `dna_sources__run` | False | Run one tool over explicitly selected provider/version sources, reuse matching results, then create a source-cited overview. |
| `call tool.inputs` | `dna_tool__inputs` | True | Validate only the technically appropriate inputs for this tool and return missing requirements. No analysis or clinical verification. |
| `call tools.catalog` | `dna_tools__catalog` | True | Read historical GenoCAT metadata and links to vetted suite adapters. |
| `call tools.media_index` | `dna_tools__media_index` | True | Read registered publisher screenshot availability. |
| `call tools.picture` | `dna_tools__picture` | False | Fetch a bounded publisher screenshot/example into a local-only cache. |
| `ui-back` | `ui_back` | False | Go back one level in the advertised navigation scope. |
| `ui-current` | `ui_current` | True | Read the current route in the advertised navigation scope. |
| `ui-navigate` | `ui_navigate` | False | Select a route without starting a workflow. |
| `ui-routes` | `ui_routes` | True | List valid navigation targets without opening a window. |
| `call ui.back` | `dna_ui__back` | False | Close the top workflow, search or drawer, otherwise restore the previous in-app menu without switching profiles. |
| `call ui.dependencies` | `dna_ui__dependencies` | False | Open the Windows dependency dialog for one known workflow. |
| `call ui.navigate` | `dna_ui__navigate` | False | Open a menu in the existing desktop GUI; returns a pending UI event until acknowledged. |
| `call ui.navigation` | `dna_ui__navigation` | False | Open or close the compact-window navigation drawer. Opening requires a window at most 700 CSS pixels wide. |
| `call ui.open_workflow` | `dna_ui__open_workflow` | False | Open a workflow form and optionally fill explicit inputs. Does not start an analysis. |
| `call ui.routes` | `dna_ui__routes` | True | List the supported classic workspace menus. |
| `call ui.state` | `dna_ui__state` | True | Read last acknowledged GUI state. Does not capture screenshots. |
| `call visual.import` | `dna_visual__import` | False | Save structured, source-labelled ancestry/trait evidence. |
| `call visual.read` | `dna_visual__read` | True | Read existing ancestry and trait reports; no new ancestry inference. |
| `call workflow.agent_handoff` | `dna_workflow__agent_handoff` | False | Export agent workspace — Create a local evidence snapshot and typed command guide for an external or local AI assistant. |
| `call workflow.ancient` | `dna_workflow__ancient` | False | Explore ancient reference data — Open ADMIXTOOLS with graphical interface and examine AADR as a reference. |
| `call workflow.archive_index` | `dna_workflow__archive_index` | False | Register the existing archive — Include the existing provider subfolders of this person in the database. |
| `call workflow.avatar_pack` | `dna_workflow__avatar_pack` | False | Prepare photo avatar — Export profile photo, uniform style and optional proven origin in a local design package. |
| `call workflow.backup` | `dna_workflow__backup` | False | Back up Ubuntu as TAR — Finish DNA SSD and write a full WSL export to the SSD, which can take a lot of space. |
| `call workflow.bam_qc` | `dna_workflow__bam_qc` | False | Check reads, mapping and coverage — Calculate alignment statistics and coverage in your own work folder. |
| `call workflow.beagle` | `dna_workflow__beagle` | False | Phase genotypes — Statistical phasing of associated alleles with an optional reference panel. |
| `call workflow.best_dataset` | `dna_workflow__best_dataset` | False | Build / renew BestDataset — Compare imported sources, select supported observed SNPs and publish a preferred versioned dataset with provenance. |
| `call workflow.chip_vcf` | `dna_workflow__chip_vcf` | False | Convert chip data to VCF — Transfer measured SNPs with matching FASTA into a documented VCF. |
| `call workflow.cmd` | `dna_workflow__cmd` | False | Windows command prompt — Open CMD in the SSD project folder. |
| `call workflow.conflicts` | `dna_workflow__conflicts` | False | Compare source conflicts — Shared variants and genotype deviations as a report. |
| `call workflow.deepvariant` | `dna_workflow__deepvariant` | False | Call variants from alignments — From BAM/CRAM and a suitable reference, generate a new VCF and gVCF. |
| `call workflow.dna_message` | `dna_workflow__dna_message` | False | DNA message studio — Encode UTF-8 text into an educational DNA alphabet, or decode the same format. |
| `call workflow.explorer` | `dna_workflow__explorer` | False | Open SSD project folder — Open results, orders and input registers in the Explorer. |
| `call workflow.export` | `dna_workflow__export` | False | Export datasets and reports — Enter reports and supporting documents into a clearly named ZIP. |
| `call workflow.family` | `dna_workflow__family` | False | Family tree and inheritance — Link profiles, track mother/father lines and calculate individual genotype inheritances. |
| `call workflow.fasta_collect` | `dna_workflow__fasta_collect` | False | Create a FASTA collection — Merge FASTA entries with unique identifiers, source list and optional sequence deduplication. |
| `call workflow.fastq_qc` | `dna_workflow__fastq_qc` | False | Check and filter FASTQ copies — Check base quality and adapters; generate filtered R1/R2 working copies. |
| `call workflow.fastq_report` | `dna_workflow__fastq_report` | False | FASTQ quality report without copying reads — Check all selected FASTQ reads with fastp; save only HTML/JSON reports. |
| `call workflow.filter` | `dna_workflow__filter` | False | Filter variants — Select FILTER and optionally DP/GQ and generate a new filtered VCF. |
| `call workflow.gatk_validate` | `dna_workflow__gatk_validate` | False | Validate VCF with GATK — Check format, alleles and reference compliance of a VCF with matching FASTA. |
| `call workflow.gramps` | `dna_workflow__gramps` | False | Gramps Desktop — pedigree, persons, sources and genealogical reports. |
| `call workflow.grampsweb` | `dna_workflow__grampsweb` | False | Gramps Web — Interactive pedigree and chromosome views. Create your own local owner account when you first visit. |
| `call workflow.hapgui` | `dna_workflow__hapgui` | False | Haplogrep interface — mtDNA classification with the installed reference tree version. |
| `call workflow.helix_export` | `dna_workflow__helix_export` | False | Exporting Personal 3D-DNA Helix — 30 coherent Q30 bases from a FASTQ read as labeled STL and colored 3MF. |
| `call workflow.ibd` | `dna_workflow__ibd` | False | Find shared DNA segments — Calculate IBD segments from phased genotypes. |
| `call workflow.identity` | `dna_workflow__identity` | False | Compare source identity — Test two VCFs on common SNPs for genotype compliance. |
| `call workflow.igv` | `dna_workflow__igv` | False | IGV Desktop — Visually control reads, coverage and variants. Select BAM/CRAM including index and appropriate reference in the program. |
| `call workflow.import` | `dna_workflow__import` | False | Import provider datasets — Assign multiple files to a provider, dataset and a person. |
| `call workflow.inspect` | `dna_workflow__inspect` | False | Inspect file format — Read headers, references, samples and quality statistics. |
| `call workflow.inventory` | `dna_workflow__inventory` | False | Register original files — Select files, create checksums and document origin. |
| `call workflow.jbrowse` | `dna_workflow__jbrowse` | False | JBrowse Desktop — Genome browser with tracks for variants and sequence data. |
| `call workflow.jupyter` | `dna_workflow__jupyter` | False | JupyterLab — Own analyses, diagrams and notebooks. The local access address appears in the started window. |
| `call workflow.kinship` | `dna_workflow__kinship` | False | Estimate relatedness — Calculate KING coefficients for a prepared multi-person VCF. |
| `call workflow.liftover_snps` | `dna_workflow__liftover_snps` | False | GRCh37 ↔ GRCh38 · Convert SNP coordinates — Convert uniquely mapped SNP calls with target FASTA and Chain. |
| `call workflow.merge` | `dna_workflow__merge` | False | Prepare a multi-sample VCF — Compile sources as separate samples, with documented sample names. |
| `call workflow.missing` | `dna_workflow__missing` | False | Check missing downloads — Create a checklist for existing and still needed file types. |
| `call workflow.mito` | `dna_workflow__mito` | False | Estimate maternal haplogroup — Evaluate an mtDNA-VCF with the installed Phylotree. |
| `call workflow.model_readiness` | `dna_workflow__model_readiness` | False | Check sequence model inputs — Check sequence length and ambiguity against five long-range benchmark tasks before installing models. |
| `call workflow.multiqc` | `dna_workflow__multiqc` | False | Combine quality reports — Select a folder with fastp, SAMtools and other quality reports. |
| `call workflow.normalize` | `dna_workflow__normalize` | False | Normalise VCF — Check reference alleles, align variants to the left and split multiple alleles. |
| `call workflow.ocgui` | `dna_workflow__ocgui` | False | OpenCRAVAT interface — Local variation interface. Select input files in the interface. |
| `call workflow.opencravat_run` | `dna_workflow__opencravat_run` | False | Annotate health-related variants — Annotate ClinVar and gnomAD locally and generate tables. |
| `call workflow.pca` | `dna_workflow__pca` | False | Visualise ancestry PCA — Represent a prepared common cohort after LD thinning as PCA. |
| `call workflow.peddy` | `dna_workflow__peddy` | False | Check VCF and pedigree — Peddy checks genotype proximity, outliers, and specified family roles. |
| `call workflow.pgs` | `dna_workflow__pgs` | False | Calculate a polygenic score — Apply a published weighting model to your prepared genotypes. |
| `call workflow.pharmcat` | `dna_workflow__pharmcat` | False | Explore pharmacogenetics — Evaluate a suitable GRCh38-VCF with PharmCAT. |
| `call workflow.powershell` | `dna_workflow__powershell` | False | PowerShell — Open Windows PowerShell in the SSD Project folder. |
| `call workflow.profile_activate` | `dna_workflow__profile_activate` | False | Prefer tested SNP selection — Register validated editions and prefer for suitable SNP tools. |
| `call workflow.profile_analyze` | `dna_workflow__profile_analyze` | False | Compare registered SNP sources — Compare only already imported genotype sources. Check all file types collected under Prepare files together. |
| `call workflow.profile_generate` | `dna_workflow__profile_generate` | False | Create a cleaned SNP selection — From the complete profile analysis, a comprehensible best selection of observed SNPs can be generated. |
| `call workflow.profile_refresh` | `dna_workflow__profile_refresh` | False | Renew Best Selection — Re-analyze profile sources, create SNP selection and replace current selections. |
| `call workflow.profile_view` | `dna_workflow__profile_view` | False | Evidence-backed DNA profile — View source quality, XX/XY notes and results per person. |
| `call workflow.provider_export` | `dna_workflow__provider_export` | False | Inspect 23andMe exports — Check report, origin segments, pedigree JSON, raw data, R6 or phased data as separate sources. |
| `call workflow.ref_export` | `dna_workflow__ref_export` | False | Export a reference panel — 1000 genomes or HGDP for a chromosome as VCF. |
| `call workflow.report` | `dna_workflow__report` | False | Create a research report — Create a printable source and results report for that person. |
| `call workflow.research_synthesis` | `dna_workflow__research_synthesis` | False | Create a combined research report — Compile source reports, local tests and final profiles with proof of origin. |
| `call workflow.rfmix` | `dna_workflow__rfmix` | False | Model local ancestry — Model origin along a chromosome with labeled reference samples. |
| `call workflow.roh` | `dna_workflow__roh` | False | Find runs of homozygosity — Calculate ROH with PLINK 1.9 from an appropriate genotype marker panel. |
| `call workflow.sarek` | `dna_workflow__sarek` | False | Reanalyse WGS from FASTQ — Start a local Sarek pipeline with your reads and reference. |
| `call workflow.sequence_explore` | `dna_workflow__sequence_explore` | False | Explore six frames & motifs — Explore both strands, six reading frames, IUPAC motifs and sequence composition. |
| `call workflow.sequence_extract` | `dna_workflow__sequence_extract` | False | Extract a sequence interval — Read a section from FASTA or FASTQ; index and output remain in the order. |
| `call workflow.sequence_stats` | `dna_workflow__sequence_stats` | False | Inspect FASTA / FASTQ — Test sequence lengths, GC, unknown bases and FASTQ quality with visible sample size. |
| `call workflow.sequence_transform` | `dna_workflow__sequence_transform` | False | Reverse Complement / Translation — Complement a selected section or translate it in the first reading frame. |
| `call workflow.seqviz_view` | `dna_workflow__seqviz_view` | False | View sequence with SeqViz — Linear and circular sequence view locally in the EXE; additionally offline export. |
| `call workflow.storybook` | `dna_workflow__storybook` | False | Export a haplogroup storybook — Mother line, father line, Neanderthal and today as an illustrated PDF with sources. |
| `call workflow.terminal` | `dna_workflow__terminal` | False | Ubuntu terminal — Use all installed Linux commands and start your own SSD container runtime. |
| `call workflow.truvari` | `dna_workflow__truvari` | False | Compare structural variants — Compare two compatible SV VCFs using explicit parameters. |
| `call workflow.ugene` | `dna_workflow__ugene` | False | Opening the UGEN — Optional portable sequence and alignment surface start. |
| `call workflow.variant_convert` | `dna_workflow__variant_convert` | False | Repack VCF / BCF — Convert variant formats without adding genotypes or relabelling reference builds. |
| `call workflow.variant_evidence_audit` | `dna_workflow__variant_evidence_audit` | False | Audit variant evidence — Read every VCF record and account for no-calls, filters, ploidy and selected-sample evidence. |
| `call workflow.variant_index` | `dna_workflow__variant_index` | False | Index source variants — Store genotypes and quality fields from selected VCFs separately. |
| `call workflow.vcf_qc` | `dna_workflow__vcf_qc` | False | Measure variant quality — Generate statistics on FILTER, genotypes, depth and quality fields. |
| `call workflow.vep` | `dna_workflow__vep` | False | Annotate genes and transcripts — Use the local Ensembl VEP cache 116 for GRCh38. |
| `call workflow.versions` | `dna_workflow__versions` | False | Installation and versions — Open the documented installation, tool versions and exams. |
| `call workflow.visual` | `dna_workflow__visual` | False | Ancestry and appearance — Offline world map, origin parts and schematic avatar with feature probabilities. |
| `call workflow.whatshap` | `dna_workflow__whatshap` | False | Phase using sequencing reads — WhatsHap uses matching reads in addition to statistical reference panels. |
| `call workflow.wslstart` | `dna_workflow__wslstart` | False | Start Ubuntu — Launches Ubuntu and the container runtime without terminal windows. |
| `call workflow.wslstop` | `dna_workflow__wslstop` | False | Stop WSL — Terminate ALL WSL distributions on this computer and the shared paging file, and ongoing WSL evaluations are interrupted. |
| `call workflow.yhaplo` | `dna_workflow__yhaplo` | False | Estimate paternal haplogroup — Examine Y-DNA data with yhaplo. |
| `call workflows.cancel` | `dna_workflows__cancel` | False | Request cancellation of a workflow and its current child. |
| `call workflows.configure` | `dna_workflows__configure` | False | Remember reviewed task inputs for a workflow and future autofill. |
| `call workflows.list` | `dna_workflows__list` | True | Shared workflow recipes, runs and saved inheritance evidence. |
| `call workflows.plan` | `dna_workflows__plan` | True | Plan explicit reusable steps and required inputs; starts no tools. |
| `call workflows.start` | `dna_workflows__start` | False | Explicitly run ready workflow steps, reuse sealed results and persist missing prerequisites. |
| `call workflows.status` | `dna_workflows__status` | True | Read a persisted workflow and its step log. |
| `call workspace.evidence` | `dna_workspace__evidence` | True | Existing source-backed profile evidence; never infer ancestry from names. |
| `call workspace.snapshot` | `dna_workspace__snapshot` | True | Profiles, registered sources, jobs and settings. Pass catalog_token to skip an unchanged tool catalog. |

## Mcp Aliases

- `list_jobs` — job.list
- `preview_workflow` — workflow.&lt;task&gt;
- `profile_evidence` — workspace.evidence
- `read_job` — job.read
- `read_result` — result.read_text
- `request_cancel` — job.cancel
- `run_workflow` — workflow.&lt;task&gt;
- `workspace` — workspace.snapshot

## Catalog Tasks

- `agent_handoff` — Export agent workspace
- `ancient` — Explore ancient reference data
- `archive_index` — Register the existing archive
- `avatar_pack` — Prepare photo avatar
- `backup` — Back up Ubuntu as TAR
- `bam_qc` — Check reads, mapping and coverage
- `beagle` — Phase genotypes
- `best_dataset` — Build / renew BestDataset
- `chip_vcf` — Convert chip data to VCF
- `cmd` — Windows command prompt
- `conflicts` — Compare source conflicts
- `deepvariant` — Call variants from alignments
- `dna_message` — DNA message studio
- `explorer` — Open SSD project folder
- `export` — Export datasets and reports
- `family` — Family tree and inheritance
- `fasta_collect` — Create a FASTA collection
- `fastq_qc` — Check and filter FASTQ copies
- `fastq_report` — FASTQ quality report without copying reads
- `filter` — Filter variants
- `gatk_validate` — Validate VCF with GATK
- `gramps` — Gramps Desktop
- `grampsweb` — Gramps Web
- `hapgui` — Haplogrep interface
- `helix_export` — Exporting Personal 3D-DNA Helix
- `ibd` — Find shared DNA segments
- `identity` — Compare source identity
- `igv` — IGV Desktop
- `import` — Import provider datasets
- `inspect` — Inspect file format
- `inventory` — Register original files
- `jbrowse` — JBrowse Desktop
- `jupyter` — JupyterLab
- `kinship` — Estimate relatedness
- `liftover_snps` — GRCh37 ↔ GRCh38 · Convert SNP coordinates
- `merge` — Prepare a multi-sample VCF
- `missing` — Check missing downloads
- `mito` — Estimate maternal haplogroup
- `model_readiness` — Check sequence model inputs
- `multiqc` — Combine quality reports
- `normalize` — Normalise VCF
- `ocgui` — OpenCRAVAT interface
- `opencravat_run` — Annotate health-related variants
- `pca` — Visualise ancestry PCA
- `peddy` — Check VCF and pedigree
- `pgs` — Calculate a polygenic score
- `pharmcat` — Explore pharmacogenetics
- `powershell` — PowerShell
- `profile_activate` — Prefer tested SNP selection
- `profile_analyze` — Compare registered SNP sources
- `profile_generate` — Create a cleaned SNP selection
- `profile_refresh` — Renew Best Selection
- `profile_view` — Evidence-backed DNA profile
- `provider_export` — Inspect 23andMe exports
- `ref_export` — Export a reference panel
- `report` — Create a research report
- `research_synthesis` — Create a combined research report
- `rfmix` — Model local ancestry
- `roh` — Find runs of homozygosity
- `sarek` — Reanalyse WGS from FASTQ
- `sequence_explore` — Explore six frames & motifs
- `sequence_extract` — Extract a sequence interval
- `sequence_stats` — Inspect FASTA / FASTQ
- `sequence_transform` — Reverse Complement / Translation
- `seqviz_view` — View sequence with SeqViz
- `storybook` — Export a haplogroup storybook
- `terminal` — Ubuntu terminal
- `truvari` — Compare structural variants
- `ugene` — Opening the UGEN
- `variant_convert` — Repack VCF / BCF
- `variant_evidence_audit` — Audit variant evidence
- `variant_index` — Index source variants
- `vcf_qc` — Measure variant quality
- `vep` — Annotate genes and transcripts
- `versions` — Installation and versions
- `visual` — Ancestry and appearance
- `whatshap` — Phase using sequencing reads
- `wslstart` — Start Ubuntu
- `wslstop` — Stop WSL
- `yhaplo` — Estimate paternal haplogroup

## Workflows

- `ancestry` — Ancestry & lineages
- `family` — Family & transmission
- `fitness` — Fitness scores
- `health` — Health research
- `medication` — Medication research
- `nutrition` — Nutrition scores
- `prepare` — Prepare files
- `sequence_research` — Sequence exploration
- `variant_review` — Variant evidence review

## Tools

- `admixtools` — manual
- `bcftools` — samtools
- `beagle` — java
- `biopython` — windows-pip
- `deepvariant` — deepvariant
- `docker` — docker
- `document-ocr` — document-ocr
- `document-reader` — windows-pip
- `document-translation` — document-translation
- `fastp` — apt
- `gatk` — gatk
- `gramps` — windows-manual
- `hap-ibd` — hap-ibd
- `haplogrep` — haplogrep
- `helix-3d` — windows-pip
- `igv` — windows-zip
- `java-windows` — windows-zip
- `jbrowse` — windows-manual
- `jupyter-windows` — windows-pip
- `linux-shell` — manual
- `mosdepth` — binary
- `multiqc` — pip
- `nextflow` — nextflow
- `open-cravat` — pip
- `opencravat-models` — opencravat-models
- `peddy` — isolated-pip
- `pgsc-calc` — nextflow-pipeline
- `pharmcat` — java
- `plink19` — apt
- `plink2` — plink
- `plotly` — pip
- `pyfastx` — windows-pip
- `pyliftover` — windows-pip
- `pysam` — pip
- `rfmix` — rfmix
- `samtools` — samtools
- `sarek` — nextflow-pipeline
- `sequence-python` — windows-pip
- `seqviz` — visual-seqviz
- `snps` — pip
- `storybook-pdf` — windows-pip
- `truvari` — isolated-pip
- `ugene` — windows-ugene
- `vep` — vep
- `vep-cache` — vep-cache
- `whatshap` — isolated-pip
- `yhaplo` — pip

## Csharp Dialogs

- `csharp.check_files` — Check files and import them locally
- `csharp.folder_browser` — Select local data folder
- `csharp.import_files` — Import DNA files locally
- `csharp.new_person` — Neue Person
- `csharp.open_files` — Select local files
- `csharp.source_database` — Source database

## Languages

- `am` — አማርኛ
- `ar` — العربية
- `cs` — Čeština
- `de` — Deutsch
- `el` — Ελληνικά
- `en` — English
- `es` — Español
- `fa` — فارسی
- `fil` — Filipino
- `fr` — Français
- `ha` — Hausa
- `hi` — हिन्दी
- `hu` — Magyar
- `hy` — Հայերեն
- `id` — Bahasa Indonesia
- `it` — Italiano
- `ja` — 日本語
- `ka` — ქართული
- `ko` — 한국어
- `mn` — Монгол
- `ms` — Bahasa Melayu
- `ne` — नेपाली
- `nl` — Nederlands
- `pl` — Polski
- `pt` — Português
- `ro` — Română
- `ru` — Русский
- `so` — Soomaali
- `sv` — Svenska
- `sw` — Kiswahili
- `th` — ไทย
- `tr` — Türkçe
- `uk` — Українська
- `ur` — اردو
- `vi` — Tiếng Việt
- `zh-Hans` — 简体中文

## Ui Routes

- `agents`
- `ai`
- `ancestry`
- `artwork`
- `creative`
- `dashboard`
- `donations`
- `family`
- `feedback`
- `file-manager`
- `findings`
- `genocat`
- `health`
- `import`
- `intake`
- `jobs`
- `matching`
- `notices`
- `optional-assets`
- `plugins`
- `profile`
- `quality`
- `reports`
- `samples`
- `sequences`
- `settings`
- `sources`
- `tools`
- `variants`
- `versions`
- `workflows`

<!-- features-sha256 944d6abf3d135b3dfa83de44d10519abfe7df64b47c0134f0d16d78d03351413 -->
