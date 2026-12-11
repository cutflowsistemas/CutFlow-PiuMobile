/**
 * Todo o CSS do módulo, num texto só para o Shadow DOM. A ORDEM É A CASCATA do app original: estilos
 * base, depois a identidade do Piu Core e por último verdict.css e painel.css (no original, carregados
 * sob demanda; por isso o tema usa o prefixo html:root). As fontes ficam fora, em pagina.css.
 */
import antes from './sombra-antes.css?inline';
import icons from '../styles/icons.css?inline';
import tokens from '../styles/tokens.css?inline';
import base from '../styles/base.css?inline';
import shell from '../styles/shell.css?inline';
import common from '../styles/common.css?inline';
import importar from '../styles/importar.css?inline';
import notas from '../styles/notas.css?inline';
import auditoria from '../styles/auditoria.css?inline';
import drawer from '../styles/drawer.css?inline';
import simulador from '../styles/simulador.css?inline';
import clientesIa from '../styles/clientes-ia.css?inline';
import overlays from '../styles/overlays.css?inline';
import responsive from '../styles/responsive.css?inline';
import extras from '../styles/extras.css?inline';
import telas from '../styles/telas.css?inline';
import tema from '../tema-cutflow/cutflow-tema.css?inline';
import temaInicio from '../tema-cutflow/tema-inicio-notas.css?inline';
import temaImportar from '../tema-cutflow/tema-importar-auditoria.css?inline';
import temaDemais from '../tema-cutflow/tema-demais.css?inline';
import verdict from '../styles/verdict.css?inline';
import painel from '../styles/painel.css?inline';
import depois from './sombra-depois.css?inline';
import { paraSombra } from './sombra';

export const CSS = paraSombra([
  antes, icons, tokens, base, shell, common, importar, notas, auditoria, drawer, simulador, clientesIa,
  overlays, responsive, extras, telas, tema, temaInicio, temaImportar, temaDemais, verdict, painel, depois,
].join('\n'));
