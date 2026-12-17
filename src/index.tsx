import { callable, definePlugin } from "@decky/api";
import {
  ButtonItem, Dropdown, Field, PanelSection, PanelSectionRow, Router, SliderField,
  staticClasses, ToggleField,
} from "@decky/ui";
import { useEffect, useState } from "react";
import { FaRegCommentDots } from "react-icons/fa";

type Voz = { id: string; nome: string };
type Personagem = { nome: string; fala: string; voz: string };
type Estado = {
  instalado: boolean; ligado: boolean; status: string; jogo: string;
  ultima: { personagem: string; voz: string; texto: string } | null;
  config: { velocidade: number; regiao: number; remover_voz: boolean; atraso_ms: number; voz_padrao: string };
  vozes: Voz[]; personagens: Personagem[];
};

const estado = callable<[], Estado>("estado");
const instalar = callable<[], void>("instalar");
const ligar = callable<[jogo: string], void>("ligar");
const desligar = callable<[], void>("desligar");
const salvar = callable<[mudancas: Record<string, unknown>], void>("salvar");
const definirVoz = callable<[personagem: string, voz: string], void>("definir_voz");
const testarVoz = callable<[voz: string], void>("testar_voz");

function Painel() {
  const [e, setE] = useState<Estado | null>(null);
  const atualizar = () => estado().then(setE);
  useEffect(() => {
    atualizar();
    const t = setInterval(atualizar, 1000);
    return () => clearInterval(t);
  }, []);
  if (!e) return null;

  const opcoes = e.vozes.map((v) => ({ data: v.id, label: v.nome }));
  const mudar = (m: Record<string, unknown>) => salvar(m).then(atualizar);

  if (!e.instalado)
    return (
      <PanelSection>
        <PanelSectionRow><Field label="Status" description={e.status} /></PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={() => instalar()}>Instalar componentes (~150 MB)</ButtonItem>
        </PanelSectionRow>
      </PanelSection>
    );

  return (
    <>
      <PanelSection>
        <PanelSectionRow>
          <ToggleField
            label="Narrar legendas"
            description={e.status}
            checked={e.ligado}
            onChange={(on) => (on ? ligar(Router.MainRunningApp?.display_name ?? "") : desligar()).then(atualizar)}
          />
        </PanelSectionRow>
        {e.ultima && (
          <PanelSectionRow>
            <Field label={e.ultima.personagem || "Sem nome"} description={e.ultima.texto} />
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <ToggleField
            label="Tirar a voz original"
            description="Remove a fala do jogo e mantém música e efeitos (experimental)"
            checked={e.config.remover_voz}
            onChange={(v) => mudar({ remover_voz: v })}
          />
        </PanelSectionRow>
        {e.config.remover_voz && (
          <PanelSectionRow>
            <SliderField label="Ajuste do removedor (ms)" value={e.config.atraso_ms} min={0} max={80} step={5}
              showValue onChange={(v) => mudar({ atraso_ms: v })} />
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <SliderField label="Velocidade da fala" value={e.config.velocidade} min={0.7} max={1.5} step={0.05}
            showValue onChange={(v) => mudar({ velocidade: v })} />
        </PanelSectionRow>
        <PanelSectionRow>
          <SliderField label="Área da legenda (% de baixo)" value={Math.round(e.config.regiao * 100)} min={10} max={50}
            step={5} showValue onChange={(v) => mudar({ regiao: v / 100 })} />
        </PanelSectionRow>
      </PanelSection>

      <PanelSection title={`Personagens${e.jogo ? ` · ${e.jogo}` : ""}`}>
        <PanelSectionRow>
          <Field label="Sem nome na legenda" childrenContainerWidth="max">
            <Dropdown rgOptions={opcoes} selectedOption={e.config.voz_padrao}
              onChange={(o) => mudar({ voz_padrao: o.data })} />
          </Field>
        </PanelSectionRow>
        {e.personagens.map((p) => (
          <PanelSectionRow key={p.nome}>
            <Field label={p.nome} description={p.fala} childrenContainerWidth="max">
              <Dropdown rgOptions={opcoes} selectedOption={p.voz} strDefaultLabel="Automática"
                onChange={(o) => definirVoz(p.nome, o.data).then(() => testarVoz(o.data)).then(atualizar)} />
            </Field>
          </PanelSectionRow>
        ))}
        {!e.personagens.length && (
          <PanelSectionRow>
            <Field description="Ative o nome de quem fala nas legendas do jogo para cada personagem ter sua voz." />
          </PanelSectionRow>
        )}
      </PanelSection>
    </>
  );
}

export default definePlugin(() => ({
  name: "Narrador",
  titleView: <div className={staticClasses.Title}>Narrador</div>,
  content: <Painel />,
  icon: <FaRegCommentDots />,
}));
