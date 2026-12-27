(() => {
  "use strict";

  function create(records) {
    if (!window.MiniSearch) {
      throw new Error("The search library could not be loaded.");
    }
    const index = new window.MiniSearch({
      fields: ["title", "content"],
      storeFields: ["title", "path", "collection"],
      tokenize: text => text.match(/[A-Z]+(?=[A-Z][a-z]|\b)|[A-Z]?[a-z]+|\d+/g) || [],
      searchOptions: {
        boost: { title: 8 },
        combineWith: "AND",
        prefix: true,
      },
    });
    index.addAll(records);
    return index;
  }

  function query(index, text) {
    return index.search(text, {
      boost: { title: 8 },
      combineWith: "AND",
      prefix: true,
    }).slice(0, 8);
  }

  window.TeloceSiteSearch = { create, query };
})();
