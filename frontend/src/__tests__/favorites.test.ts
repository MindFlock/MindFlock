import { describe, expect, it } from "vitest";
import { favoriteMenuLabel, favoriteStateText, sortFavorites, type FavoriteRow } from "../lib/favorites";
import MENU_SRC from "../lib/sessionMenu.ts?raw";
import ROW_SRC from "../components/sidebar/SidebarRow.tsx?raw";
import BAR_SRC from "../components/sidebar/Sidebar.tsx?raw";
import FOOT_SRC from "../components/sidebar/SidebarFooter.tsx?raw";
import APP_SRC from "../App.tsx?raw";
import STORE_SRC from "../state/store.ts?raw";
import DLG_SRC from "../components/dialogs/FavoritesDialog.tsx?raw";

describe("favorites", () => {
  it("lists open first, then closed, then gone, each by name", () => {
    const rows: FavoriteRow[] = [
      { title: "zeta", state: "closed" },
      { title: "gone-one", state: "gone" },
      { title: "beta", state: "open" },
      { title: "alpha", state: "closed" },
      { title: "omega", state: "open" },
    ];
    expect(sortFavorites(rows, (t) => t).map((r) => r.title)).toEqual(["beta", "omega", "alpha", "zeta", "gone-one"]);
  });

  it("says what each row is", () => {
    expect(favoriteStateText({ title: "a", state: "open" })).toBe("open");
    expect(favoriteStateText({ title: "a", state: "closed" })).toBe("closed");
    expect(favoriteStateText({ title: "a", state: "gone", wiped: true })).toBe("deleted");
    expect(favoriteStateText({ title: "a", state: "gone" })).toBe("not found");
  });

  it("the menu item reads as a switch", () => {
    expect(favoriteMenuLabel({ favorite: true })).toBe("In favorites");
    expect(favoriteMenuLabel({})).toBe("Add to favorites");
  });

  it("is wired: menu item, the pin in the row's card, footer button beside Recently closed, dialog mounted", () => {
    const menu = MENU_SRC;
    expect(menu).toContain('key: "favorite"');
    expect(menu).toMatch(/setFavorite\(title, !inst\.favorite\)/);
    const row = ROW_SRC;
    expect(row).toMatch(/inst\.favorite && \(\s*<span className="fav-mark"/);
    // The 1.0 footer (SPEC §5.3): Recently closed, then Favorites.
    const foot = FOOT_SRC;
    expect(foot).toMatch(/id="recent-btn"[\s\S]*id="favorites-btn"/);
    expect(foot).toContain('openDialogFor("favorites")');
    expect(BAR_SRC).toContain("<SidebarFooter");
    expect(APP_SRC).toContain("<FavoritesDialog />");
    expect(STORE_SRC).toContain('| "favorites"');
    const dlg = DLG_SRC;
    // Reopen is the shared one: the row shows at the click.
    expect(dlg).toContain("reopenFromList({ id: r.entry_id");
    expect(dlg).toContain('"/api/favorites"');
  });
});
