import { callable, definePlugin } from "@decky/api";
import {
  ButtonItem, ConfirmModal, Dropdown, Field, PanelSection, PanelSectionRow, Router, showModal,
  SliderField, staticClasses, ToggleField,
} from "@decky/ui";
import { useEffect, useState } from "react";
import { FaRegCommentDots } from "react-icons/fa";

type Voz = { id: string; nome: string };
type Personagem = { nome: string; fala: string; voz: string };
type Estado = {
  instalado: boolean; ligado: boolean; status: string; jogo: string;
  ultima: { personagem: string; voz: string; texto: string } | null;
  config: { velocidade: number; regiao: number; remover_voz: boolean; voz_centro: number; abaixar: number; voz_padrao: string;
    reconhecer_voz: boolean; limiar_voz: number; nucleos: number };
  vozes: Voz[]; personagens: Personagem[];
};

const estado = callable<[], Estado>("estado");
const instalar = callable<[], void>("instalar");
const ligar = callable<[jogo: string], void>("ligar");
const desligar = callable<[], void>("desligar");
const salvar = callable<[mudancas: Record<string, unknown>], void>("salvar");
const definirVoz = callable<[personagem: string, voz: string], void>("definir_voz");
const testarVoz = callable<[voz: string], void>("testar_voz");
const esquecerVozes = callable<[], void>("esquecer_vozes");
const lerLog = callable<[], string>("ler_log");

async function mostrarLog() {
  const texto = await lerLog();
  showModal(
    <ConfirmModal strTitle="Log do SubVoice (mais recente primeiro)" strOKButtonText="Fechar" bAlertDialog>
      <pre style={{ whiteSpace: "pre-wrap", wordBreak: "break-word", fontSize: "11px", maxHeight: "60vh", overflowY: "auto", margin: 0 }}>
        {texto}
      </pre>
    </ConfirmModal>,
  );
}

const BotaoLog = () => (
  <PanelSectionRow>
    <ButtonItem layout="below" onClick={mostrarLog}>Ver log</ButtonItem>
  </PanelSectionRow>
);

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
          <ButtonItem layout="below" onClick={() => instalar()}>Instalar componentes (~200 MB)</ButtonItem>
        </PanelSectionRow>
        <BotaoLog />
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
            description="Corta o canal central do som 5.1, onde ficam os diálogos. Ligue antes de abrir o jogo."
            checked={e.config.remover_voz}
            onChange={(v) => mudar({ remover_voz: v })}
          />
        </PanelSectionRow>
        {e.config.remover_voz && (
          <>
            <PanelSectionRow>
              <SliderField label="Voz original (canal central)" value={Math.round(e.config.voz_centro * 100)}
                min={0} max={100} step={10} showValue
                description="0% corta os diálogos; suba se sumir efeito importante"
                onChange={(v) => mudar({ voz_centro: v / 100 })} />
            </PanelSectionRow>
            <PanelSectionRow>
              <SliderField label="Abaixar o jogo ao narrar (%)" value={Math.round(e.config.abaixar * 100)}
                min={0} max={90} step={10} showValue
                onChange={(v) => mudar({ abaixar: v / 100 })} />
            </PanelSectionRow>
          </>
        )}
        <PanelSectionRow>
          <SliderField label="Velocidade da fala" value={e.config.velocidade} min={0.7} max={1.5} step={0.05}
            showValue onChange={(v) => mudar({ velocidade: v })} />
        </PanelSectionRow>
        <PanelSectionRow>
          <SliderField label="Área da legenda (% de baixo)" value={Math.round(e.config.regiao * 100)} min={10} max={50}
            step={5} showValue onChange={(v) => mudar({ regiao: v / 100 })} />
        </PanelSectionRow>
        <PanelSectionRow>
          <SliderField label="Núcleos para a voz" value={e.config.nucleos} min={1} max={8} step={1} showValue
            description="Mais = voz sai mais rápido; menos = jogo mais liso"
            onChange={(v) => mudar({ nucleos: v })} />
        </PanelSectionRow>
        <BotaoLog />
      </PanelSection>

      <PanelSection title={`Personagens${e.jogo ? ` · ${e.jogo}` : ""}`}>
        <PanelSectionRow>
          <ToggleField
            label="Reconhecer pela voz"
            description="Identifica quem fala pela voz original, mesmo sem nome na legenda"
            checked={e.config.reconhecer_voz}
            onChange={(v) => mudar({ reconhecer_voz: v })}
          />
        </PanelSectionRow>
        {e.config.reconhecer_voz && (
          <PanelSectionRow>
            <SliderField label="Rigor para separar vozes" value={e.config.limiar_voz} min={0.3} max={0.8} step={0.05}
              showValue description="Suba se juntar personagens diferentes; desça se o mesmo virar vários"
              onChange={(v) => mudar({ limiar_voz: v })} />
          </PanelSectionRow>
        )}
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
            <Field description="Os personagens aparecem aqui conforme falam." />
          </PanelSectionRow>
        )}
        {e.config.reconhecer_voz && e.personagens.some((p) => p.nome.startsWith("Voz ")) && (
          <PanelSectionRow>
            <ButtonItem layout="below" onClick={() => esquecerVozes().then(atualizar)}>
              Esquecer vozes deste jogo
            </ButtonItem>
          </PanelSectionRow>
        )}
      </PanelSection>
    </>
  );
}

export default definePlugin(() => ({
  name: "SubVoice",
  titleView: <div className={staticClasses.Title}>SubVoice</div>,
  content: <Painel />,
  icon: <FaRegCommentDots />,
}));
