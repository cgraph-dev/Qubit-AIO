# Dashboard source reconciliation

Tracked dashboard JSX and shipped route declarations. Excludes runtime plugins, generated DOM and indirect spread handlers. Local definitions are hints only. Browser evidence is historical.

Regenerate with `node scripts/dashboard_control_inventory.cjs --summary`. Omit `--summary` for the individual control, handler and historical evidence records.

Found 79 paths including conditional chat routes, 60 distinct navigation targets and 1338 JSX control sites. Unresolved navigation targets — none. Old paths absent today — /qubit-office2, /qubit-office3.

Of 783 original rows, 587 have one candidate in the same file with matching tag and selected attributes, 51 have several and 22 lack identifying attributes. The remaining 123 have no match under these rules. None of these categories proves a control was removed or that an action succeeded.

| Path | Owner | Navigation | Overlay declarations | Historical clean widths | Historical sample size |
| --- | --- | --- | --- | --- | --- |
| `/` | `RootRedirect` | — | — | 390, 1440 | — |
| `/sessions` | `SessionsPage` | yes | — | 390, 1440 | 13 |
| `/files` | `FilesPage` | yes | — | 390, 1440 | 4 |
| `/analytics` | `AnalyticsPage` | yes | — | 390, 1440 | — |
| `/models` | `ModelsPage` | yes | — | 390, 1440 | 8 |
| `/qubit-models` | `() => <DashboardRouteAlias pathname="/models" />` | yes | qubit-models | 390, 1440 | — |
| `/model` | `() => <DashboardRouteAlias pathname="/models" />` | — | — | — | — |
| `/providers` | `() => <DashboardRouteAlias pathname="/models" />` | — | — | — | — |
| `/model-providers` | `() => <DashboardRouteAlias pathname="/models" />` | — | — | — | — |
| `/models/providers` | `() => <DashboardRouteAlias pathname="/models" />` | — | — | — | — |
| `/logs` | `LogsPage` | yes | — | 390, 1440 | 8 |
| `/cron` | `CronPage` | yes | — | 390, 1440 | — |
| `/skills` | `SkillsPage` | yes | — | 390, 1440 | 9 |
| `/plugins` | `PluginsPage` | yes | — | 390, 1440 | 9 |
| `/mcp` | `McpPage` | yes | — | 390, 1440 | 6 |
| `/pairing` | `PairingPage` | yes | — | 390, 1440 | 4 |
| `/channels` | `ChannelsPage` | yes | — | 390, 1440 | 5 |
| `/webhooks` | `WebhooksPage` | yes | — | 390, 1440 | 3 |
| `/system` | `SystemPage` | yes | — | 390, 1440 | 10 |
| `/gateway` | `() => <DashboardRouteAlias pathname="/system" hash="#gateway" />` | — | — | — | — |
| `/agents` | `AgentsPage` | yes | — | 390, 1440 | — |
| `/profiles` | `ProfilesPage` | yes | — | 390, 1440 | 5 |
| `/profiles/new` | `ProfileBuilderPage` | — | — | 390, 1440 | — |
| `/config` | `ConfigPage` | yes | — | 390, 1440 | 6 |
| `/env` | `EnvPage` | yes | — | 390, 1440 | 6 |
| `/keys` | `() => <DashboardRouteAlias pathname="/env" />` | — | — | — | — |
| `/docs` | `DocsPage` | — | — | 390, 1440 | — |
| `/guide` | `GuidePage` | yes | — | 390, 1440 | — |
| `/voice-edit` | `VoiceEditPage` | yes | — | 390, 1440 | — |
| `/agent-workspace` | `AgentWorkspacePage` | yes | — | 390, 1440 | — |
| `/nodes` | `NodesPage` | yes | — | 390, 1440 | — |
| `/devices` | `DevicesPage` | yes | qubit-devices | 390, 1440 | — |
| `/session-ops` | `SessionOpsPage` | yes | — | 390, 1440 | — |
| `/worktrees` | `WorktreesPage` | yes | — | 390, 1440 | — |
| `/checkpoints` | `CheckpointsPage` | yes | — | 390, 1440 | — |
| `/qubit-board-admin` | `BoardAdminPage` | yes | — | 390, 1440 | — |
| `/qubit-task-inbox` | `TaskInboxPage` | yes | — | 390, 1440 | — |
| `/qubit-talk` | `TalkPage` | yes | — | 390, 1440 | — |
| `/qubit-scheduler` | `SchedulerMediaPage` | yes | — | 390, 1440 | — |
| `/admin/skills-review` | `SkillsReviewPage` | yes | — | 390, 1440 | — |
| `/admin/mcp-calls` | `McpCallsPage` | yes | — | 390, 1440 | — |
| `/admin/users` | `UsersAdminPage` | yes | — | 390, 1440 | — |
| `/canvas` | `CanvasPage` | yes | — | 390, 1440 | — |
| `/qubit-taskflows` | `TaskflowsPage` | yes | — | 390, 1440 | — |
| `/qubit-tasks` | `TasksPage` | yes | — | 390, 1440 | — |
| `/qubit-memory` | `MemoryBackendsPage` | yes | — | 390, 1440 | — |
| `/webchat` | `WebChatPage` | yes | — | 390, 1440 | — |
| `/qubit-bot` | `QubitBotPage` | yes | — | 390, 1440 | — |
| `/qubit-harness-router` | `HarnessRouterPage` | yes | — | 390, 1440 | — |
| `/open-viking` | `OpenVikingStudioPage` | yes | — | 390, 1440 | — |
| `/open-viking/retrieval` | `OpenVikingRetrievalPage` | — | — | 390, 1440 | — |
| `/open-viking/uploads` | `OpenVikingUploadsPage` | — | — | 390, 1440 | — |
| `/open-viking/agent-hub` | `OpenVikingAgentHubPage` | — | — | 390, 1440 | — |
| `/open-viking/resources` | `OpenVikingResourcesPage` | — | — | 390, 1440 | — |
| `/open-viking/context-store` | `OpenVikingPage` | yes | — | 390, 1440 | — |
| `/computer` | `ComputerWorkspacePage` | yes | — | 390, 1440 | — |
| `/agent-cards` | `AgentCardsPage` | yes | — | 390, 1440 | — |
| `/kitchen` | `KitchenPage` | yes | — | 390, 1440 | — |
| `/omniroute` | `OmniRoutePage` | yes | — | 390, 1440 | — |
| `/qubit-tv` | `QubitTvPage` | yes | — | 390, 1440 | — |
| `/sakuga-gallery` | `SakugaGalleryPage` | — | — | 390, 1440 | — |
| `/qubit-office` | `OfficeLauncherPage` | yes | — | 390, 1440 | — |
| `/qubit-workbench` | `ServerDocumentHandoff` | yes | — | — | — |
| `/qubit-workbench/session/:sessionId` | `ServerDocumentHandoff` | — | — | — | — |
| `/wb` | `ServerDocumentHandoff` | — | — | — | — |
| `/wb/session/:sessionId` | `ServerDocumentHandoff` | — | — | — | — |
| `/chat` | `TerminalChatPage` | yes | — | 390, 1440 | — |
| `/qubit-chat` | `ChatRouteSink` | yes | — | 390, 1440 | — |
| `/achievements` | `qubit-achievements` | yes | qubit-achievements | 390, 1440 | — |
| `/kanban` | `kanban` | yes | kanban | 390, 1440 | — |
| `/qubit-approvals` | `qubit-approvals` | — | qubit-approvals | 390, 1440 | — |
| `/qubit-boards` | `qubit-boards` | yes | qubit-boards | 390, 1440 | — |
| `/qubit-brand` | `qubit-brand` | — | qubit-brand | 390, 1440 | — |
| `/qubit-gateway` | `qubit-gateway` | yes | qubit-gateway | 390, 1440 | — |
| `/qubit-hud` | `qubit-hud` | yes | qubit-hud | 390, 1440 | — |
| `/memory` | `qubit-memory` | yes | qubit-memory | 390, 1440 | — |
| `/operations` | `qubit-ops` | yes | qubit-ops | 390, 1440 | — |
| `/reports` | `qubit-reports` | yes | qubit-reports | 390, 1440 | — |
| `/qubit-runtime` | `qubit-runtime` | yes | qubit-runtime | 390, 1440 | — |
