import { SKILL_TIMEOUT_MS, structuredFrom } from "@/lib/api/client";

const READ_WINDOWS_APP_TOOL = "read_windows_app";
const CHANGE_WINDOWS_APP_TOOL = "change_windows_app";
const CHECK_FOR_UPDATE_TOOL = "check_for_update";
const INSTALL_UPDATE_TOOL = "install_update";
const INSTALL_AGENT_PROVIDER_TOOL = "install_agent_provider";
const LIST_SKILL_AGENTS_TOOL = "list_skill_agents";
const INSTALL_SKILL_TOOL = "install_skill";
const REMOVE_SKILL_TOOL = "remove_skill";

/** `SkillMode` in schemas.py: how an agent with a folder of its own gets the skill, a link or a copy of its own. */
export type SkillMode = "symlink" | "copy";

/** `WindowsApp` in schemas.py: the Windows app by the clock, when it is what started the server. */
export type WindowsApp = {
  version: string;
  /** The newer version there is to update to. */
  update: string | null;
  updating: boolean;
  start_at_sign_in: boolean;
  /** Its Agent Skill, when it is installed. */
  skill: {
    /** The agents it is for, as the skills CLI names them. */
    agents: string[];
    mode: SkillMode;
  } | null;
};

/** `SkillAgent` in schemas.py: an agent the skills CLI knows, which the Agent Skill can be installed for. */
export type SkillAgent = {
  id: string;
  name: string;
  /** Where it reads its skills from. */
  folder: string;
  /** Whether it reads the shared folder, which always has the skill. */
  shares: boolean;
  /** Whether it is on this computer. */
  detected: boolean;
};

/** `SkillAgents` in schemas.py. */
export type SkillAgents = {
  /** The person's folder, which the agents' folders are in. */
  home: string;
  shared: string;
  agents: SkillAgent[];
  /** The ids of the agents on this computer that have the skill. */
  installed: string[];
};

export async function readWindowsApp(): Promise<WindowsApp | null> {
  const structured = await structuredFrom(READ_WINDOWS_APP_TOOL, {});
  return (structured.windows_app as WindowsApp | null) ?? null;
}

export async function changeWindowsApp(changes: {
  start_at_sign_in?: boolean;
}): Promise<WindowsApp> {
  return (await structuredFrom(CHANGE_WINDOWS_APP_TOOL, changes)) as WindowsApp;
}

export async function checkForUpdate(): Promise<WindowsApp> {
  return (await structuredFrom(CHECK_FOR_UPDATE_TOOL, {})) as WindowsApp;
}

export async function installUpdate(): Promise<WindowsApp> {
  return (await structuredFrom(INSTALL_UPDATE_TOOL, {})) as WindowsApp;
}

export async function installAgentProvider(
  agentProvider: string,
): Promise<WindowsApp> {
  return (await structuredFrom(INSTALL_AGENT_PROVIDER_TOOL, {
    agent_provider: agentProvider,
  })) as WindowsApp;
}

export async function listSkillAgents(): Promise<SkillAgents> {
  return (await structuredFrom(
    LIST_SKILL_AGENTS_TOOL,
    {},
    SKILL_TIMEOUT_MS,
  )) as SkillAgents;
}

export async function installSkill(
  agents: string[],
  mode: SkillMode,
): Promise<WindowsApp> {
  return (await structuredFrom(
    INSTALL_SKILL_TOOL,
    { agents, mode },
    SKILL_TIMEOUT_MS,
  )) as WindowsApp;
}

export async function removeSkill(): Promise<WindowsApp> {
  return (await structuredFrom(
    REMOVE_SKILL_TOOL,
    {},
    SKILL_TIMEOUT_MS,
  )) as WindowsApp;
}
