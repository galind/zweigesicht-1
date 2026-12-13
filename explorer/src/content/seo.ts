import type { Metadata } from 'next';
import { aboutDescription } from './about';

export const ORIGIN = 'https://zweigesicht-1.guillemgalindo.com';
const title = 'Marco Lang Zweigesicht-1 — Interactive ML-01 Movement';
const description =
  "Explore Marco Lang's Zweigesicht-1 and Calibre ML-01 in an interactive 3D movement viewer. Inspect its components, construction and movement architecture.";
const image = `${ORIGIN}/images/zweigesicht-1-separated-71ba2d171225.jpg`;
const imageAlt =
  'Exploded CAD view of the Zweigesicht-1 Calibre ML-01 movement with authored surface finishes';

const url = `${ORIGIN}/`;
export const homepageMetadata: Metadata = {
  title,
  description,
  alternates: { canonical: url },
  openGraph: {
    type: 'website',
    title,
    description,
    url,
    siteName: 'Marco Lang Zweigesicht-1',
    images: [
      {
        url: image,
        width: 2560,
        height: 1440,
        type: 'image/jpeg',
        alt: imageAlt,
      },
    ],
  },
  twitter: {
    card: 'summary_large_image',
    title,
    description,
    images: [{ url: image, alt: imageAlt }],
  },
};

export const websiteSchema = {
  '@context': 'https://schema.org',
  '@graph': [
    {
      '@type': 'WebSite',
      '@id': `${ORIGIN}/#website`,
      url,
      name: title,
    },
    {
      '@type': 'WebApplication',
      url,
      name: 'Marco Lang Zweigesicht-1 — Calibre ML-01 interactive movement viewer',
      description: aboutDescription,
      image,
      isPartOf: { '@id': `${ORIGIN}/#website` },
      about: [
        { '@type': 'Thing', name: 'Marco Lang Zweigesicht-1' },
        { '@type': 'Thing', name: 'Calibre ML-01' },
      ],
    },
  ],
};
