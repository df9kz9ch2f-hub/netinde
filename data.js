// Barèmes micro-entreprise 2026 (métropole). Vérifiés le 21/12/2026.
// À relire chaque 1er janvier et 1er juillet : c'est la seule maintenance obligatoire du site.
window.MICRO = {
  updated: '21 décembre 2026',
  activities: {
    vente:   { label: 'Vente de marchandises (BIC)',               social: 12.3, cfp: 0.1, vl: 1.0, plafond: 203100, tva: 'vente',    abattement: 71 },
    bicCom:  { label: 'Prestations de services commerciales (BIC)', social: 21.2, cfp: 0.1, vl: 1.7, plafond: 83600,  tva: 'services', abattement: 50 },
    bicArt:  { label: 'Prestations de services artisanales (BIC)',  social: 21.2, cfp: 0.3, vl: 1.7, plafond: 83600,  tva: 'services', abattement: 50 },
    bnc:     { label: 'Profession libérale non réglementée (BNC)',  social: 25.6, cfp: 0.2, vl: 2.2, plafond: 83600,  tva: 'services', abattement: 34 },
    cipav:   { label: 'Profession libérale réglementée (Cipav)',    social: 23.2, cfp: 0.2, vl: 2.2, plafond: 83600,  tva: 'services', abattement: 34 }
  },
  tva: {
    vente:    { base: 85000, majore: 93500 },
    services: { base: 37500, majore: 41250 }
  },
  acre: { avant: 50, apres: 25 } // % de réduction des cotisations sociales : création avant / à partir du 1er juillet 2026
};

window.eur = (n, d = 0) => new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR', maximumFractionDigits: d, minimumFractionDigits: d }).format(isFinite(n) ? n : 0);
window.num = id => { const v = parseFloat(String(document.getElementById(id).value).replace(',', '.')); return isFinite(v) ? v : 0; };
window.activityOptions = sel => {
  sel.innerHTML = Object.entries(MICRO.activities).map(([k, a]) => `<option value="${k}">${a.label}</option>`).join('');
};
