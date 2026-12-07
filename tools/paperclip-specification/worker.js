// SPDX-FileCopyrightText: 2026 maninblack
// SPDX-License-Identifier: Apache-2.0

import { readFile } from "node:fs/promises";
import { definePlugin, runWorker } from "@paperclipai/plugin-sdk";

const snapshot = JSON.parse(await readFile(new URL("./snapshot.json", import.meta.url), "utf8"));
const unavailable = { status: 404, body: { error: "Specification unavailable" } };
let projects;

const plugin = definePlugin({
  async setup(ctx) {
    projects = ctx.projects;
  },
  async onApiRequest({ companyId, params, actor }) {
    if (companyId !== snapshot.binding.companyId || params.projectId !== snapshot.binding.projectId || !actor.userId) {
      return unavailable;
    }
    // This host version authorizes plugin routes at company level. Limit the
    // pilot to the private project's configured decision owner as well.
    const project = await projects.get(params.projectId, companyId);
    if (project?.decisionOwnerUserId !== actor.userId) return unavailable;
    return { status: 200, body: snapshot.document };
  },
});

export default plugin;
runWorker(plugin, import.meta.url);
