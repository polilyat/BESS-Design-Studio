import { readFileSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { resolve, join } from 'node:path';

if (!process.argv[2]) throw new Error('Usage: node scripts/import-review-atlas.mjs <approved Review-06 directory>');
const root = resolve(process.argv[2]);
// Review-06 a0986b2. Copy declarative drawing data only.
function read(name, sha) {
  const bytes = readFileSync(join(root, name));
  const canonical = bytes.toString('utf8').replaceAll('\r\n','\n');
  const digests = [bytes, canonical, canonical.replaceAll('\n','\r\n')].map(data=>createHash('sha256').update(data).digest('hex'));
  if (!digests.includes(sha)) throw new Error('Unexpected source revision: '+name);
  return canonical;
}
const html = read('atlas.html','f4f33de03aec825e70e44c582d77242ad80f509fbb911b1a08c85abd6699fdad');
const profile = read('profile-data.js','4bfb4244bfdefaafe06286c282b916983da16b9e55cff130efe2d47a7fac2520');
const atlas = JSON.parse(html.match(/<script id="atlas-data" type="application\/json">([\s\S]*?)<\/script>/)[1]);
const {profiles,sources,assignment} = JSON.parse(profile.trim().replace(/^window\.StudioProfiles\s*=\s*/,'').replace(/;$/,''));
const boards = atlas.order.map(id=>{
  const {group,title,state,view,fields,action,feedback,entry,fixture,art,separateFields} = atlas.boards[id];
  if (!profiles[assignment[id]]) throw new Error('Missing source profile for '+id);
  return {id,group,title,state,view,fields,action,feedback,entry,fixture,art,separateFields,profile:assignment[id]};
});
if (new Set(boards.map(b=>b.id)).size!==224 || boards.length!==224) throw new Error('Incomplete Review-06 catalogue');
for (const url of Object.values(atlas.assets)) if(!/^data:image\/(?:png|webp);base64,/.test(url))throw new Error('Unsupported drawing asset');
const file = new URL('../src/features/reference-atlas/review06.json',import.meta.url);
writeFileSync(file,JSON.stringify({groups:atlas.groups,assets:atlas.assets,profiles,sources,boards})+'\n');
console.log(boards.length+' reference screens imported.');
