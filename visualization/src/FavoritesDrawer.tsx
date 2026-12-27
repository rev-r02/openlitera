import { useContext } from "react";
import { Star, Trash2, X } from "lucide-react";
import { Badge, NavContext } from "./components";
import { favorites, useFavorites } from "./favorites";
import { PROVIDER_LABEL } from "./api-data";

/**
 * Панель «Избранное».
 *
 * Список живёт в localStorage, поэтому переживает перезагрузку и зависит от
 * браузера. Открытие — из звезды в шапке (состояние держит Shell).
 */
export function FavoritesDrawer({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const items = useFavorites();
  const nav = useContext(NavContext);

  if (!open) return null;

  return (
    <div className="drawer-backdrop" role="presentation" onClick={onClose}>
      <aside
        className="drawer"
        role="dialog"
        aria-label="Избранное"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="drawer-head">
          <div>
            <h2>Избранное</h2>
            <p>
              {items.length === 0
                ? "Пока пусто"
                : `${items.length} запис${
                    items.length === 1 ? "ь" : items.length < 5 ? "и" : "ей"
                  } · хранятся в этом браузере`}
            </p>
          </div>
          <div className="drawer-spacer" />
          <button type="button" className="icon-btn" aria-label="Закрыть" onClick={onClose}>
            <X />
          </button>
        </div>

        <div className="drawer-body">
          {items.length === 0 ? (
            <div className="empty">
              <Star />
              <h3>Закладок пока нет</h3>
              <p>
                Нажмите на звезду в карточке записи — она останется здесь после
                перезагрузки страницы.
              </p>
            </div>
          ) : (
            <>
              <ul className="fav-list">
                {items.map((item) => (
                  <li key={`${item.provider}:${item.id}`} className="fav-item">
                    <button
                      type="button"
                      className="fav-main"
                      onClick={() => {
                        onClose();
                        nav?.({ kind: "record", provider: item.provider, record: item.id });
                      }}
                    >
                      <span className="fav-title">{item.title}</span>
                      <span className="fav-sub">{item.subtitle}</span>
                      <span className="fav-meta">
                        <Badge tone="neutral">{PROVIDER_LABEL[item.provider] ?? item.provider}</Badge>
                      </span>
                    </button>
                    <div className="fav-actions">
                      <button
                        type="button"
                        className="icon-btn"
                        aria-label="Убрать из избранного"
                        title="Убрать из избранного"
                        onClick={() => favorites.remove(item.provider, item.id)}
                      >
                        <Trash2 />
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
              <div className="row" style={{ marginTop: 16 }}>
                <button type="button" className="btn ghost small" onClick={() => favorites.clear()}>
                  <Trash2 />
                  Очистить список
                </button>
              </div>
            </>
          )}
        </div>
      </aside>
    </div>
  );
}