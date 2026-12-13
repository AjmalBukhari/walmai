import { describe, expect, it } from 'vitest';
import { isUrlLike, normalizeUrl } from './browser';

describe('isUrlLike', () => {
  it('accepts explicit http(s) URLs', () => {
    expect(isUrlLike('https://example.com')).toBe(true);
    expect(isUrlLike('http://localhost:8000/v1/walmai/info')).toBe(true);
  });

  it('accepts bare hosts, localhost and IPs', () => {
    expect(isUrlLike('example.com')).toBe(true);
    expect(isUrlLike('example.com/path?q=1')).toBe(true);
    expect(isUrlLike('localhost:8000')).toBe(true);
    expect(isUrlLike('192.168.1.50/admin')).toBe(true);
  });

  it('rejects plain search queries', () => {
    expect(isUrlLike('')).toBe(false);
    expect(isUrlLike('albert einstein')).toBe(false); // spaces → search
    expect(isUrlLike('who was napoleon')).toBe(false);
  });
});

describe('normalizeUrl', () => {
  it('keeps explicit schemes untouched', () => {
    expect(normalizeUrl('https://example.com')).toBe('https://example.com');
    expect(normalizeUrl('http://x.io/a')).toBe('http://x.io/a');
  });

  it('adds https to bare hosts', () => {
    expect(normalizeUrl('example.com')).toBe('https://example.com');
  });

  it('adds http to localhost and IPs', () => {
    expect(normalizeUrl('localhost:8000')).toBe('http://localhost:8000');
    expect(normalizeUrl('192.168.1.1')).toBe('http://192.168.1.1');
  });

  it('passes empty input through', () => {
    expect(normalizeUrl('')).toBe('');
  });
});
