module.exports = {
  agents: {
    defaults: {
      skills: ["github", "weather"],
    },
    list: [
      { id: "writer" },
      { id: "docs", skills: ["github", "weather", "docs-search"] },
      { id: "locked-down", skills: [] },
    ],
  },
};
