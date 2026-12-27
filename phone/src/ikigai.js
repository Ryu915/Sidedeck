// Ikigai's colours, each after a traditional Japanese one: an accent, the paper-like colour
// the text is written in, a quieter one for labels, and the near-black ground it all sits on,
// tinted the same way: lacquer, indigo night, deep tea, and so on.
export const IKIGAI = {
  shu: { name: 'Shu · vermilion', accent: '#c8553d', text: '#ece6da', quiet: '#8f877b', ground: '#140b08' },
  ai: { name: 'Ai · indigo', accent: '#5a7fb5', text: '#e4e6ea', quiet: '#7f8898', ground: '#080c16' },
  matcha: { name: 'Matcha · green tea', accent: '#8fa36b', text: '#e9e7d8', quiet: '#8c8b78', ground: '#0b100a' },
  sakura: { name: 'Sakura · cherry blossom', accent: '#e29bb0', text: '#f2e8e6', quiet: '#998b8c', ground: '#150b0f' },
  yamabuki: { name: 'Yamabuki · kerria gold', accent: '#d9a441', text: '#efe6d2', quiet: '#958a73', ground: '#130f07' },
  fuji: { name: 'Fuji · wisteria', accent: '#9b8fd0', text: '#e9e6f0', quiet: '#8a8698', ground: '#0e0b17' },
  sumi: { name: 'Sumi · ink', accent: '#a9a39a', text: '#e8e5df', quiet: '#85817a', ground: '#0d0d0c' },
  // Light ones: ink on paper, for daytime and bright rooms.
  washi: { name: 'Washi · paper and vermilion', accent: '#b5402a', text: '#2a2520', quiet: '#8b8274', ground: '#f2ede3', light: true },
  kinari: { name: 'Kinari · cotton and indigo', accent: '#33598a', text: '#23252c', quiet: '#837c70', ground: '#ebe4d6', light: true },
  hai: { name: 'Hai · ash and moss', accent: '#5e7a3c', text: '#262724', quiet: '#7e7e76', ground: '#e3e2dc', light: true },
  usubeni: { name: 'Usubeni · pale rose', accent: '#b04a68', text: '#2e2427', quiet: '#8f7f82', ground: '#f3e9e8', light: true },
  // Bold ones: a coloured ground and one accent that stands right out against it.
  kinkon: { name: 'Kin to kon · gold on navy', accent: '#f0b93a', text: '#e9e3d2', quiet: '#7f8ba5', ground: '#15233d', bold: true },
  hisui: { name: 'Hisui · coral on jade', accent: '#ff8a5c', text: '#e5efe9', quiet: '#80a59c', ground: '#1d3a35', bold: true },
  azuki: { name: 'Azuki · matcha on red bean', accent: '#9ccf6e', text: '#eedfcc', quiet: '#a48a79', ground: '#3b2621', bold: true },
  ume: { name: 'Ume · gold on plum', accent: '#f5c26b', text: '#f4e4d8', quiet: '#b38c96', ground: '#461f2e', bold: true },
  yozakura: { name: 'Yozakura · blossom at night', accent: '#ff8fab', text: '#efe6f0', quiet: '#8f88a3', ground: '#272236', bold: true },
  koi: { name: 'Koi · orange on slate', accent: '#f47a2f', text: '#eae7e0', quiet: '#88867f', ground: '#2a2b2e', bold: true },
  sora: { name: 'Sora · vermilion on sky', accent: '#d8432a', text: '#1d2c3b', quiet: '#6f8194', ground: '#d7e5ee', bold: true, light: true },
}

/** The three rows Settings shows the colours in. */
export const IKIGAI_GROUPS = [
  ['Night', (c) => !c.light && !c.bold],
  ['Paper', (c) => c.light && !c.bold],
  ['Bold', (c) => c.bold],
]
