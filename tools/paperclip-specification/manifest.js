// SPDX-FileCopyrightText: 2026 maninblack
// SPDX-License-Identifier: Apache-2.0

export default {
  id: "sdv-lab.vision-specification",
  apiVersion: 1,
  version: "0.1.0",
  displayName: "Vision Specification",
  description: "Read the Vision Pilot assessment recovery specification and offline evidence.",
  author: "SDV Engineering",
  categories: ["ui"],
  capabilities: ["ui.detailTab.register", "projects.read", "api.routes.register"],
  entrypoints: { worker: "./dist/worker.js", ui: "./dist/ui" },
  apiRoutes: [{
    routeKey: "assessment-recovery",
    method: "GET",
    path: "/projects/:projectId/assessment-recovery",
    auth: "board",
    capability: "api.routes.register",
    companyResolution: { from: "query", key: "companyId" },
  }],
  ui: {
    slots: [{
      type: "detailTab",
      id: "specification",
      displayName: "Specification",
      exportName: "SpecificationTab",
      entityTypes: ["project"],
    }],
  },
};
