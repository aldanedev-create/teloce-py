(() => {
  "use strict";

  const repoUrl = "https://github.com/aldanedev-create/teloce-py/";

  function preferredTheme() {
    try {
      const saved = window.localStorage.getItem("teloce-docs-theme");
      if (saved === "light" || saved === "dark") return saved;
    } catch (error) {
      console.warn("[teloce-site] Could not read the saved theme preference.", error);
    }
    return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function slugify(value) {
    return String(value)
      .toLowerCase()
      .trim()
      .replace(/[^\w\s-]/g, "")
      .replace(/[\s_-]+/g, "-")
      .replace(/^-+|-+$/g, "");
  }

  function routeForSource(source, pageBySource, router, heading = "") {
    const page = pageBySource.get(source);
    if (!page) return null;
    return router.url(page.path, heading ? { h: heading } : {});
  }

  function rewriteLinks(container, page, pageBySource, router) {
    const markdownSource = page.markdownSource || `docs/${page.source}`;
    const markdownUrl = new URL(`https://docs.invalid/${markdownSource}`);
    for (const link of container.querySelectorAll("a[href]")) {
      const href = link.getAttribute("href");
      if (!href) continue;
      if (href.startsWith("#/")) continue;
      if (href.startsWith("#")) {
        const heading = decodeURIComponent(href.slice(1));
        link.setAttribute("href", router.url(page.path || "/", { h: heading }));
        continue;
      }

      let target;
      try {
        target = new URL(href, markdownUrl);
      } catch {
        continue;
      }
      if (target.origin !== markdownUrl.origin) continue;

      let path;
      try {
        path = decodeURIComponent(target.pathname).replace(/^\/+/, "");
      } catch (error) {
        console.warn("[teloce-site] Could not decode a documentation link.", error);
        path = target.pathname.replace(/^\/+/, "");
      }
      const source = path.startsWith("docs/") ? path.slice("docs/".length) : null;
      const localRoute = source && routeForSource(
        source,
        pageBySource,
        router,
        target.hash ? decodeURIComponent(target.hash.slice(1)) : "",
      );
      if (localRoute) {
        link.setAttribute("href", localRoute);
        continue;
      }
      const gitView = /\.[^/]+$/.test(path) ? "blob" : "tree";
      link.setAttribute("href", `${repoUrl}${gitView}/main/${path}${target.search}${target.hash}`);
      link.setAttribute("rel", "noopener noreferrer");
    }
  }

  function buildHeadings(container, page, router) {
    const usedIds = new Set();
    return [...container.querySelectorAll("h2, h3")].map(heading => {
      const base = slugify(heading.textContent) || "section";
      let id = base;
      let suffix = 2;
      while (usedIds.has(id)) id = `${base}-${suffix++}`;
      usedIds.add(id);
      heading.id = id;
      return {
        id,
        title: heading.textContent.trim(),
        level: Number(heading.tagName.slice(1)),
        href: router.url(page.path, { h: id }),
      };
    });
  }

  function addCopyButtons(container) {
    for (const pre of container.querySelectorAll("pre")) {
      if (!pre.querySelector("code")) continue;
      const wrapper = document.createElement("div");
      wrapper.className = "code-block";
      const button = document.createElement("button");
      button.className = "code-copy-button";
      button.type = "button";
      button.dataset.copyCode = "";
      button.textContent = "Copy";
      button.setAttribute("aria-label", "Copy code to clipboard");
      pre.parentNode.insertBefore(wrapper, pre);
      wrapper.append(pre, button);
    }
  }

  window.siteApp = function siteApp() {
    let router;
    let pagesByPath = new Map();
    let pagesBySource = new Map();
    let uiPagesByPath = new Map();
    let renderedPath = "";
    let homeLoaded = false;
    let searchIndex = null;
    let searchReturnFocus = null;

    return {
      groups: [],
      topLinks: [],
      version: "",
      hasUnreleasedChanges: false,
      uiComponents: [],
      uiPage: null,
      uiLoadError: "",
      page: null,
      pageCopyStatus: "",
      headings: [],
      homeMarkdown: "",
      renderedMarkdown: "",
      currentPath: "/",
      theme: "light",
      searchOpen: false,
      searchLoading: false,
      searchError: "",
      searchQuery: "",
      searchResults: [],
      searchSelectedIndex: 0,
      isHome: true,
      notFound: false,
      loading: true,
      loadError: "",
      sidebarOpen: false,

      async init() {
        router = window.TeloceSiteRouter;
        this.setTheme(preferredTheme(), false);
        document.addEventListener("keydown", event => {
          if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
            event.preventDefault();
            this.openSearch();
          } else if (event.key === "Escape" && this.searchOpen) {
            event.preventDefault();
            this.closeSearch();
          }
        });
        document.addEventListener("click", async event => {
          if (!(event.target instanceof Element)) return;
          const button = event.target.closest("button[data-copy-code]");
          if (!button) return;
          const code = button.closest(".code-block")?.querySelector("code");
          if (!code) return;
          try {
            await window.navigator.clipboard.writeText(code.textContent || "");
            button.textContent = "Copied";
            button.setAttribute("aria-label", "Code copied to clipboard");
          } catch (error) {
            button.textContent = "Copy failed";
            button.setAttribute("aria-label", "Could not copy code");
            console.warn("[teloce-site] Could not copy code to the clipboard.", error);
          }
        });
        try {
          const response = await fetch(new URL("content/navigation.json", document.baseURI));
          if (!response.ok) throw new Error(`Navigation could not be loaded (${response.status}).`);
          const navigation = await response.json();
          this.groups = [...navigation.groups, ...(navigation.specialGroups || [])];
          this.topLinks = navigation.topLinks || [];
          this.version = navigation.version || "";
          this.hasUnreleasedChanges = Boolean(navigation.hasUnreleasedChanges);
          const pages = this.groups.flatMap(group => group.pages);
          const collections = new Map();
          for (const page of pages) {
            if (!collections.has(page.collection)) collections.set(page.collection, []);
            collections.get(page.collection).push(page);
          }
          for (const collectionPages of collections.values()) {
            collectionPages.forEach((page, index) => {
              const previous = collectionPages[index - 1];
              const next = collectionPages[index + 1];
              page.previous = previous
                ? { title: previous.title, href: router.url(previous.path) }
                : null;
              page.next = next ? { title: next.title, href: router.url(next.path) } : null;
              const breadcrumbPath = page.collection === "docs"
                ? "/docs/readme"
                : page.collection === "learn"
                  ? "/learn/readme"
                  : `/${page.collection}`;
              page.breadcrumbUrl = router.url(breadcrumbPath);
            });
          }
          pagesByPath = new Map(pages.map(page => [page.path, page]));
          pagesBySource = new Map(pages.map(page => [page.source, page]));
          try {
            const uiResponse = await fetch(new URL("content/ui-components.json", document.baseURI));
            if (!uiResponse.ok) throw new Error(`UI component data could not be loaded (${uiResponse.status}).`);
            this.uiComponents = await uiResponse.json();
            for (const [index, component] of this.uiComponents.entries()) {
              const previous = this.uiComponents[index - 1];
              const next = this.uiComponents[index + 1];
              component.previous = previous
                ? { title: previous.title, href: router.url(previous.path) }
                : null;
              component.next = next ? { title: next.title, href: router.url(next.path) } : null;
            }
            uiPagesByPath = new Map(this.uiComponents.map(component => [component.path, component]));
          } catch (error) {
            this.uiLoadError = error instanceof Error
              ? error.message
              : "The UI component gallery could not be loaded.";
          }
          if (!window.location.hash) {
            window.history.replaceState(
              window.history.state,
              "",
              `${window.location.pathname}${window.location.search}#/`,
            );
          }
          router.subscribe(route => { void this.loadRoute(route); });
          await this.loadRoute(router.current());
        } catch (error) {
          this.loading = false;
          this.loadError = error instanceof Error ? error.message : "The site navigation could not be loaded.";
        }
      },

      pageUrl(page) {
        return router.url(page.path);
      },

      componentUrl(component) {
        return router.url(component.path);
      },

      rawPageUrl(page) {
        return new URL(page.rawUrl, document.baseURI).href;
      },

      async copyPageMarkdown(page) {
        try {
          const response = await fetch(new URL(page.rawUrl, document.baseURI));
          if (!response.ok) throw new Error(`Markdown could not be loaded (${response.status}).`);
          await window.navigator.clipboard.writeText(await response.text());
          this.pageCopyStatus = "Markdown copied";
        } catch (error) {
          this.pageCopyStatus = "Copy failed";
          console.warn(
            "[teloce-site] Could not copy the raw Markdown page.",
            error,
          );
        }
      },

      isActive(page) {
        return this.currentPath === page.path;
      },

      uiDemoUrl(component) {
        const url = new URL(component.demoUrl, document.baseURI);
        url.searchParams.set("theme", this.theme);
        return url.href;
      },

      setTheme(theme, persist = true) {
        this.theme = theme;
        document.documentElement.dataset.theme = theme;
        const themeColor = document.querySelector('meta[name="theme-color"]');
        if (themeColor) themeColor.content = theme === "dark" ? "#0d1421" : "#f6f7fb";
        if (!persist) return;
        try {
          window.localStorage.setItem("teloce-docs-theme", theme);
        } catch (error) {
          console.warn("[teloce-site] Could not save the theme preference.", error);
        }
      },

      toggleTheme() {
        this.setTheme(this.theme === "dark" ? "light" : "dark");
      },

      openSearch() {
        if (!this.searchOpen) searchReturnFocus = document.activeElement;
        this.searchOpen = true;
        this.searchError = "";
        this.searchQuery = "";
        this.searchResults = [];
        this.searchSelectedIndex = 0;
        void this.$nextTick(() => this.$refs.searchInput?.focus());
        if (!searchIndex && !this.searchLoading) void this.loadSearchIndex();
      },

      async loadSearchIndex() {
        this.searchLoading = true;
        try {
          const response = await fetch(new URL("content/search-index.json", document.baseURI));
          if (!response.ok) throw new Error(`Search index could not be loaded (${response.status}).`);
          const records = await response.json();
          searchIndex = window.TeloceSiteSearch.create(records);
          this.updateSearchResults();
        } catch (error) {
          this.searchError = error instanceof Error ? error.message : "Search is unavailable.";
        } finally {
          this.searchLoading = false;
        }
      },

      updateSearchResults() {
        const query = this.searchQuery.trim();
        if (!query || !searchIndex) {
          this.searchResults = [];
          this.searchSelectedIndex = 0;
          return;
        }
        this.searchResults = window.TeloceSiteSearch.query(searchIndex, query);
        this.searchSelectedIndex = Math.min(
          this.searchSelectedIndex,
          Math.max(0, this.searchResults.length - 1),
        );
      },

      searchResultCollection(collection) {
        const labels = {
          home: "Home",
          docs: "Docs",
          learn: "Learn",
          ui: "UI",
          blog: "Blog",
          examples: "Examples",
          community: "Community",
        };
        return labels[collection] || "Docs";
      },

      moveSearchSelection(direction) {
        if (!this.searchResults.length) return;
        const count = this.searchResults.length;
        this.searchSelectedIndex = (this.searchSelectedIndex + direction + count) % count;
      },

      selectSearchResult(result) {
        if (!result) return;
        this.closeSearch();
        router.navigate(result.path);
      },

      closeSearch() {
        this.searchOpen = false;
        void this.$nextTick(() => {
          if (searchReturnFocus?.isConnected) searchReturnFocus.focus();
          searchReturnFocus = null;
        });
      },

      trapSearchFocus(event) {
        if (event.key !== "Tab") return;
        const items = [...event.currentTarget.querySelectorAll(
          'input:not([disabled]), button:not([disabled])',
        )].filter(item => item.getClientRects().length);
        if (!items.length) {
          event.preventDefault();
          return;
        }
        const first = items[0];
        const last = items[items.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      },

      async loadRoute(route) {
        this.currentPath = route.path;
        this.sidebarOpen = false;
        this.notFound = false;
        this.loadError = "";
        this.pageCopyStatus = "";
        if (route.path === "/") {
          this.isHome = true;
          this.page = null;
          this.uiPage = null;
          this.headings = [];
          this.renderedMarkdown = "";
          document.title = "Teloce - Python-native frontend tools";
          if (homeLoaded) {
            this.loading = false;
            window.scrollTo(0, 0);
            return;
          }
          this.loading = true;
          try {
            const response = await fetch(new URL("content/home.md", document.baseURI));
            if (!response.ok) throw new Error(`The home page could not be loaded (${response.status}).`);
            const markdown = await response.text();
            const sourceHtml = window.marked.parse(markdown);
            const safeHtml = window.DOMPurify.sanitize(sourceHtml, { USE_PROFILES: { html: true } });
            const container = document.createElement("div");
            container.innerHTML = safeHtml;
            rewriteLinks(
              container,
              { slug: "", source: "home.md", markdownSource: "docs/home.md" },
              pagesBySource,
              router,
            );
            container.querySelector('a[href="#/docs/getting-started"]')?.classList.add(
              "btn",
              "btn-primary",
              "home-cta",
            );
            this.homeMarkdown = container.innerHTML;
            homeLoaded = true;
            await this.$nextTick();
            for (const code of document.querySelectorAll(".home-copy pre code")) {
              window.hljs.highlightElement(code);
            }
            window.scrollTo(0, 0);
          } catch (error) {
            this.loadError = error instanceof Error ? error.message : "The home page could not be loaded.";
          } finally {
            this.loading = false;
          }
          return;
        }

        const uiPage = uiPagesByPath.get(route.path);
        if (uiPage) {
          this.isHome = false;
          this.page = null;
          this.notFound = false;
          this.renderedMarkdown = "";
          if (this.uiPage?.path === route.path && !this.loading) {
            await this.$nextTick();
            this.scrollToHeading(route.query.get("h"));
            return;
          }
          this.loading = true;
          this.uiPage = uiPage;
          this.headings = [
            ["demo", "Live demo"],
            ["props", "Props"],
            ["events", "Events"],
            ["slots", "Slots"],
            ["example", "Example source"],
            ["implementation", "Component source"],
          ].map(([id, title]) => ({
            id,
            title,
            level: 2,
            href: router.url(uiPage.path, { h: id }),
          }));
          document.title = `${uiPage.title} - Teloce UI`;
          await this.$nextTick();
          for (const code of document.querySelectorAll(".ui-gallery-page pre code")) {
            window.hljs.highlightElement(code);
          }
          this.loading = false;
          this.scrollToHeading(route.query.get("h"));
          return;
        }

        const page = pagesByPath.get(route.path);
        if (!page) {
          this.loading = false;
          this.isHome = false;
          this.page = null;
          this.uiPage = null;
          this.headings = [];
          this.renderedMarkdown = "";
          this.loadError = route.path.startsWith("/ui/") && this.uiLoadError
            ? this.uiLoadError
            : "";
          this.notFound = !this.loadError;
          document.title = this.notFound ? "Page not found - Teloce" : "UI gallery unavailable - Teloce";
          return;
        }

        this.isHome = false;
        this.uiPage = null;
        if (renderedPath === route.path && this.renderedMarkdown) {
          await this.$nextTick();
          this.scrollToHeading(route.query.get("h"));
          return;
        }

        this.loading = true;
        this.page = page;
        this.headings = [];
        this.renderedMarkdown = "";
        renderedPath = "";
        document.title = `${page.title} - Teloce`;
        try {
          const markdownUrl = page.markdownUrl || `content/docs/${page.source}`;
          const response = await fetch(new URL(markdownUrl, document.baseURI));
          if (!response.ok) throw new Error(`This page could not be loaded (${response.status}).`);
          const markdown = await response.text();
          const sourceHtml = window.marked.parse(markdown);
          const safeHtml = window.DOMPurify.sanitize(sourceHtml, { USE_PROFILES: { html: true } });
          const container = document.createElement("div");
          container.innerHTML = safeHtml;
          container.querySelector("h1")?.remove();
          this.headings = buildHeadings(container, page, router);
          rewriteLinks(container, page, pagesBySource, router);
          addCopyButtons(container);
          this.renderedMarkdown = container.innerHTML;
          renderedPath = route.path;
          await this.$nextTick();
          for (const code of document.querySelectorAll(".doc-content pre code")) {
            window.hljs.highlightElement(code);
          }
          this.scrollToHeading(route.query.get("h"));
        } catch (error) {
          renderedPath = "";
          this.loadError = error instanceof Error ? error.message : "The documentation page could not be loaded.";
        } finally {
          this.loading = false;
        }
      },

      scrollToHeading(id) {
        if (!id) {
          window.scrollTo(0, 0);
          return;
        }
        document.getElementById(id)?.scrollIntoView({ block: "start" });
      },
    };
  };
})();
