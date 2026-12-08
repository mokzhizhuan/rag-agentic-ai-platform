/** Binary chunk-level metrics; caller supplies exhaustive relevance labels for scope. */
export function parseRelevanceLabels(text: string): number[] {
    if (!text.trim()) return [];
    const parts=text.trim().split(/[,\s]+/);
    if (parts.length>500 || parts.some(p=>!/^\d+$/.test(p)||!Number.isSafeInteger(Number(p))||Number(p)<1)) throw new Error('Enter up to 500 positive chunk IDs.');
    const ids=parts.map(Number);
    if (new Set(ids).size!==ids.length) throw new Error('Duplicate relevance labels.');
    return ids;
}
export function scoreQuality(ranked:number[], relevant:number[], k:number) {
    if (!Number.isInteger(k)||k<1||k>8||[...ranked,...relevant].some(n=>!Number.isSafeInteger(n)||n<1)||new Set(ranked).size!==ranked.length||new Set(relevant).size!==relevant.length) throw new Error('Invalid evaluation ranking.');
    const rows=ranked.slice(0,k), labels=new Set(relevant);
    const hits=rows.flatMap((n,i)=>labels.has(n)?[i+1]:[]);
    if (!labels.size) return {precision:null,recall:null,mrr:null,ndcg:null,emptyCorrect:rows.length===0};
    const ideal=Array.from({length:Math.min(k,labels.size)},(_,i)=>1/Math.log2(i+2)).reduce((a,b)=>a+b,0);
    return {precision:hits.length/k,recall:hits.length/labels.size,mrr:hits.length?1/hits[0]:0,ndcg:hits.reduce((a,i)=>a+1/Math.log2(i+1),0)/ideal,emptyCorrect:null};
}
