import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import { api, type LlmProvider, type LlmSettings, type User, mockAll } from "../api";
import {
  Card,
  ErrorNote,
  PageHeader,
  Skeleton,
  inputClass,
  primaryButton,
  secondaryButton,
} from "../components/ui";

const OTHER = "__other__";

/** Where the user chooses which language model writes the answers. */
export default function ModelPage({ user }: { user: User }) {
  const [settings, setSettings] = useState<LlmSettings | null>(null);
  const [loadError, setLoadError] = useState("");

  const [providerId, setProviderId] = useState("");
  const [apiKey, setApiKey] = useState(""); // held here only until it is sent
  const [model, setModel] = useState("");
  const [typing, setTyping] = useState(false); // typing a model name by hand
  const [models, setModels] = useState<string[] | null>(null);

  const [busy, setBusy] = useState<"" | "models" | "save" | "forget">("");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    api
      .getLlm(user.id)
      .then((s) => {
        setSettings(s);
        setProviderId(s.provider || s.providers[0]?.id || "");
        setModel(s.model);
      })
      .catch((e: Error) => setLoadError(e.message));
  }, [user.id]);

  if (loadError) {
    return (
      <>
        <Header />
        <ErrorNote>Could not load the model settings: {loadError}</ErrorNote>
      </>
    );
  }
  if (!settings) {
    return (
      <>
        <Header />
        <Card className="p-6">
          <span className="sr-only">Loading</span>
          <Skeleton lines={4} />
        </Card>
      </>
    );
  }

  const provider = settings.providers.find((p) => p.id === providerId);
  const active = settings.providers.find((p) => p.id === settings.provider);
  const hasKey = Boolean(apiKey.trim()) || Boolean(provider?.key_set);
  const choices = models ?? provider?.suggested_models ?? [];
  const useSelect = choices.length > 0 && !typing;

  function chooseProvider(id: string) {
    setProviderId(id);
    setApiKey("");
    setModels(null);
    setTyping(false);
    setModel(id === settings?.provider ? settings.model : "");
    setError("");
    setSaved(false);
  }

  async function run(kind: "models" | "save" | "forget", action: () => Promise<void>) {
    setBusy(kind);
    setError("");
    setSaved(false);
    try {
      await action();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
    }
  }

  const loadModels = () =>
    run("models", async () => {
      const list = await api.listLlmModels(user.id, providerId, apiKey.trim());
      setModels(list);
      setTyping(false);
      if (list.length > 0 && !list.includes(model)) setModel(list[0]);
    });

  function save(e: FormEvent) {
    e.preventDefault();
    void run("save", async () => {
      setSettings(await api.setLlm(user.id, { provider: providerId, model, apiKey: apiKey.trim() }));
      setApiKey(""); // sent; no reason to keep it in the page
      setSaved(true);
    });
  }

  const forget = () =>
    run("forget", async () => {
      setSettings(await api.forgetLlmKey(user.id, providerId));
      setApiKey("");
      setModels(null);
    });

  return (
    <>
      <Header />

      <div
        className={`mb-6 flex items-start gap-3 rounded-xl px-5 py-4 text-sm ${
          settings.ready ? "bg-white shadow-card" : "border border-dashed border-zinc-300"
        }`}
      >
        <span
          aria-hidden="true"
          className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${
            settings.ready ? "bg-emerald-500" : "bg-zinc-300"
          }`}
        />
        {settings.ready && active ? (
          <p className="text-zinc-600">
            Answers are written by{" "}
            <span className="font-semibold text-zinc-900">
              {active.label} · {settings.model}
            </span>
            .
          </p>
        ) : (
          <p className="text-zinc-600">
            <span className="font-semibold text-zinc-900">No model is set up.</span> Search still
            works, but it lists the most relevant sources without a written answer.
          </p>
        )}
      </div>

      <form onSubmit={save} className="grid gap-8 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Card className="divide-y divide-zinc-100">
          <Step number={1} title="Provider">
            <div className="grid gap-3 sm:grid-cols-3" role="radiogroup" aria-label="Provider">
              {settings.providers.map((p) => (
                <ProviderOption
                  key={p.id}
                  provider={p}
                  selected={p.id === providerId}
                  onSelect={() => chooseProvider(p.id)}
                />
              ))}
            </div>
          </Step>

          <Step number={2} title="API key">
            <input
              type="password"
              value={apiKey}
              onChange={(e) => {
                setApiKey(e.target.value);
                setSaved(false);
              }}
              placeholder={
                provider?.key_set
                  ? "Leave blank to keep the current key"
                  : `Paste your ${provider?.label ?? ""} API key`
              }
              aria-label="API key"
              autoComplete="off"
              spellCheck={false}
              maxLength={500}
              className={`${inputClass} w-full`}
            />
            <div className="mt-2 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-xs text-zinc-500">
              <span>{provider && keyStatus(provider)}</span>
              {provider?.key_source === "entered" && (
                <button
                  type="button"
                  onClick={() => void forget()}
                  disabled={busy !== ""}
                  className="font-medium text-zinc-600 underline decoration-zinc-300 underline-offset-2 transition hover:text-zinc-900 disabled:opacity-40"
                >
                  {busy === "forget" ? "Removing" : "Remove this key"}
                </button>
              )}
            </div>
          </Step>

          <Step number={3} title="Model">
            <div className="flex flex-wrap gap-3">
              {useSelect ? (
                <select
                  value={choices.includes(model) ? model : ""}
                  onChange={(e) => {
                    if (e.target.value === OTHER) {
                      setTyping(true);
                      setModel("");
                    } else {
                      setModel(e.target.value);
                    }
                    setSaved(false);
                  }}
                  aria-label="Model"
                  className={`${inputClass} min-w-56 flex-1 pr-8 font-medium`}
                >
                  <option value="" disabled>
                    Choose a model
                  </option>
                  {choices.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                  <option value={OTHER}>Type a model name…</option>
                </select>
              ) : (
                <input
                  value={model}
                  onChange={(e) => {
                    setModel(e.target.value);
                    setSaved(false);
                  }}
                  placeholder="Model name, as the provider writes it"
                  aria-label="Model"
                  autoComplete="off"
                  spellCheck={false}
                  maxLength={200}
                  className={`${inputClass} min-w-56 flex-1`}
                />
              )}
              <button
                type="button"
                onClick={() => void loadModels()}
                disabled={!hasKey || busy !== ""}
                className={`${secondaryButton} py-2`}
              >
                {busy === "models" ? "Loading" : models ? "Reload list" : "Load models"}
              </button>
            </div>
            <p className="mt-2 text-xs text-zinc-500">
              {models
                ? `${models.length} models are available to this key.`
                : "Load models asks the provider which models your key can use. It also checks that the key works."}
            </p>
          </Step>

          <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
            <div className="min-w-0 flex-1 text-sm" aria-live="polite">
              {error && <span className="text-red-700">{error}</span>}
              {saved && !error && <span className="text-emerald-700">Saved. New searches use this model.</span>}
            </div>
            <button
              type="submit"
              disabled={!hasKey || !model.trim() || busy !== ""}
              className={primaryButton}
            >
              {busy === "save" ? "Saving" : "Save and use this model"}
            </button>
          </div>
        </Card>

        <aside className="space-y-5 text-sm leading-relaxed text-zinc-500 lg:pt-1">
          <Note title="Where your key goes">
            {mockAll
              ? "This is demo mode: the key is not sent anywhere."
              : "It is sent once to the AI service on this machine, which keeps it in memory to call the provider. It is not written to disk or to any log, and it is never sent back to this page."}
          </Note>
          <Note title="How long it lasts">
            Until the AI service restarts. To keep a key across restarts, put it in the service's
            local .env file{provider ? ` as ${provider.key_env}` : ""}; that file is not
            committed to Git.
          </Note>
          <Note title="What the model sees">
            The question and the five most relevant passages, with personal data already
            removed. It is told to cite every claim and to say so when the passages do not
            contain the answer.
          </Note>
        </aside>
      </form>
    </>
  );
}

function Header() {
  return (
    <PageHeader
      title="Model"
      description="Choose which language model writes the answers. Retrieval is the same whichever you pick; only the wording, speed and cost of the answer change."
    />
  );
}

function keyStatus(p: LlmProvider): string {
  const hint = p.key_hint ? ` ending in ${p.key_hint}` : "";
  if (p.key_source === "entered") return `A key${hint} is held for ${p.label}.`;
  if (p.key_source === "environment") return `Using the key${hint} from ${p.key_env}.`;
  return `No key yet for ${p.label}.`;
}

function ProviderOption({
  provider,
  selected,
  onSelect,
}: {
  provider: LlmProvider;
  selected: boolean;
  onSelect: () => void;
}) {
  return (
    <button
      type="button"
      role="radio"
      aria-checked={selected}
      onClick={onSelect}
      className={`rounded-lg border px-4 py-3 text-left transition ${
        selected
          ? "border-zinc-900 bg-zinc-50 ring-1 ring-zinc-900"
          : "border-zinc-200 hover:border-zinc-300 hover:bg-zinc-50"
      }`}
    >
      <span className="block text-sm font-semibold text-zinc-900">{provider.label}</span>
      <span className="mt-1 flex items-center gap-1.5 text-xs text-zinc-500">
        <span
          aria-hidden="true"
          className={`h-1.5 w-1.5 rounded-full ${provider.key_set ? "bg-emerald-500" : "bg-zinc-300"}`}
        />
        {provider.key_set ? "Key ready" : "No key"}
      </span>
    </button>
  );
}

function Step({
  number,
  title,
  children,
}: {
  number: number;
  title: string;
  children: ReactNode;
}) {
  return (
    <section className="px-5 py-5">
      <h2 className="mb-3 flex items-center gap-2.5 text-sm font-semibold text-zinc-900">
        <span className="flex h-5 w-5 items-center justify-center rounded-full bg-zinc-900 text-[11px] font-semibold tabular-nums text-white">
          {number}
        </span>
        {title}
      </h2>
      {children}
    </section>
  );
}

function Note({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <h3 className="text-sm font-semibold text-zinc-900">{title}</h3>
      <p className="mt-1">{children}</p>
    </div>
  );
}
