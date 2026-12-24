// Build the public landing page from the same source used by FastAPI.
// Authentication, customer capabilities, and evaluator requests remain on Render.
import { readFileSync, writeFileSync, mkdirSync, copyFileSync } from 'node:fs';
const origin = 'https://punar-delivery-recovery-8erg.onrender.com';
const output = 'dist-vercel';
mkdirSync(output, { recursive: true });
const html = readFileSync('punar/home.html', 'utf8').replace(/href="\/(ops|login)(?=[?"#])/g, 'href="' + origin + '/$1');
writeFileSync(output + '/index.html', html);
copyFileSync('punar/brand.css', output + '/brand.css');
const png = Buffer.from(readFileSync('punar/brand-mark.b64', 'utf8').trim(), 'base64');
if (!png.subarray(0, 8).equals(Buffer.from([137,80,78,71,13,10,26,10]))) throw new Error('Invalid brand PNG');
writeFileSync(output + '/brand-mark.png', png);
console.log('PUNAR public frontend built with Render-hosted operational flows.');
