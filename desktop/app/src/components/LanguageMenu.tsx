// EN / FR / RW / SW, like the website's globe button.
import { LANGUAGES, useLang } from "../i18n";
import Dropdown from "./Dropdown";
import Icon from "./Icon";

export default function LanguageMenu({ buttonClass }: { buttonClass: string }) {
  const { lang, setLang, t } = useLang();
  return (
    <Dropdown
      buttonClass={buttonClass}
      label={t("Language")}
      tip={t("Language")}
      panelClass="dd-narrow"
      button={() => (
        <>
          <Icon name="globe" size={18} />
          <span className="lang-code">{lang.toUpperCase()}</span>
        </>
      )}
    >
      {(close) =>
        Object.entries(LANGUAGES).map(([code, name]) => (
          <button
            key={code}
            type="button"
            role="menuitem"
            lang={code}
            className={`dd-item${code === lang ? " dd-here" : ""}`}
            onClick={() => {
              setLang(code);
              close();
            }}
          >
            {name}
          </button>
        ))
      }
    </Dropdown>
  );
}
