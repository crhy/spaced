/* xpath-lookups FILE PLUGINPATH SECTION: time the option lookups Compiz does at start-up,
   in the old form ("//option[...]/elem") and in the descendant:: form. */
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <libxml/parser.h>
#include <libxml/xpath.h>
static double now (void) { struct timespec t; clock_gettime (CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec / 1e9; }
static int count (xmlDocPtr doc, const char *expr) {
  xmlXPathContextPtr ctx = xmlXPathNewContext (doc);
  xmlXPathObjectPtr obj = xmlXPathEvalExpression (BAD_CAST expr, ctx);
  int n = (obj && obj->nodesetval) ? obj->nodesetval->nodeNr : -1;
  xmlXPathFreeObject (obj); xmlXPathFreeContext (ctx); return n;
}
int main (int argc, char **argv) {
  const char *elems[] = { "default", "passive_grab", "allowed", "min", "max" };
  xmlDocPtr doc = xmlReadFile (argv[1], NULL, 0);
  char q[1024], forms[2][64] = { "//option", "/descendant::option" };
  snprintf (q, sizeof q, "/compiz/%s/%s//option", argv[2], argv[3]);
  xmlXPathContextPtr ctx = xmlXPathNewContext (doc);
  xmlXPathObjectPtr names = xmlXPathEvalExpression (BAD_CAST q, ctx);
  int nOpt = names->nodesetval ? names->nodesetval->nodeNr : 0;
  snprintf (q, sizeof q, "count(/compiz/%s/%s/descendant-or-self::node())", argv[2], argv[3]);
  xmlXPathObjectPtr nn = xmlXPathEvalExpression (BAD_CAST q, ctx);
  printf ("%s %s: %d options, %.0f nodes in the section\n", argv[2], argv[3], nOpt, nn->floatval);
  for (int f = 0; f < 2; f++) {
    double t0 = now (); long found = 0;
    for (int i = 0; i < nOpt; i++) {
      xmlChar *name = xmlGetProp (names->nodesetval->nodeTab[i], BAD_CAST "name");
      for (int e = 0; e < 5; e++) {
        snprintf (q, sizeof q, "/compiz/%s/%s%s[@name=\"%s\"]/%s", argv[2], argv[3], forms[f], name, elems[e]);
        found += count (doc, q);
      }
      xmlFree (name);
    }
    double t = now () - t0;
    printf ("  %-22s %4d x 5 lookups: %8.2f ms (%.1f us each), %ld nodes found\n", forms[f], nOpt, t * 1000, t * 1e6 / (nOpt * 5), found);
  }
  return 0;
}
