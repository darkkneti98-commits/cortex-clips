import { useState } from "react";
import { Seg } from "../components/ui";
import Intelligence from "./Intelligence";
import InstagramMetrics from "./InstagramMetrics";

/** Analytics = visão geral por perfil/plataforma (Intelligence) + painel do Instagram. */
export default function Analytics() {
  const [tab, setTab] = useState<"geral" | "instagram">(() => { try { return (localStorage.getItem("dme-analytics") as any) || "geral"; } catch { return "geral"; } });
  const pick = (v: "geral" | "instagram") => { setTab(v); try { localStorage.setItem("dme-analytics", v); } catch { /* */ } };
  return (
    <div className="space-y-5">
      <Seg value={tab} onChange={pick} options={[{ v: "geral", l: "Visão geral do perfil" }, { v: "instagram", l: "Instagram (conta)" }]} />
      {tab === "geral" ? <Intelligence /> : <InstagramMetrics />}
    </div>
  );
}
