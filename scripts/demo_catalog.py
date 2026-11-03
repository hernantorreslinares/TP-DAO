"""Catálogo exclusivamente simulado. Importes en pesos argentinos.

La última columna identifica precios observados en la fuente pública indicada;
los demás son estimaciones de demostración basadas en ese surtido, no cotizaciones.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class DemoProduct:
    name: str
    category: str
    price_pesos: int
    source_url: str
    observed: bool = False


# Fuente consultada el 03-11-2026. Precios sin descuento por pago, cuando se
# distingue el valor regular. Son referencias minoristas y pueden variar.
GROUPS = {
    "Almacén": ("https://diaonline.supermercadosdia.com.ar/almacen/pastas-y-arroces?page=4", """
Arroz Gallo parboil 1 kg|2980|1
Arroz Gallo largo fino 500 g|1380|1|https://diaonline.supermercadosdia.com.ar/gallo
Arroz Molinos Ala largo fino 1 kg|2350
Azúcar Ledesma clásica 1 kg|1690
Azúcar Chango común 1 kg|1740
Sal Celusal fina 500 g|1480
Purée de tomate Arcor 520 g|2250
Tomate triturado La Campagnola 500 g|2410
Lentejas secas Luengo 400 g|2680
Garbanzos secos Luengo 400 g|2740
"""),
    "Bebidas sin alcohol": ("https://diaonline.supermercadosdia.com.ar/coke-cocacola", """
Coca-Cola original 2,25 l|6100|1
Coca-Cola Zero 2,25 l|6100|1
Sprite lima limón 2,25 l|5800
Fanta naranja 2,25 l|5800
Pepsi cola 2,25 l|4900
Agua mineral Villavicencio 1,5 l|2400
Agua mineral Eco de los Andes 1,5 l|2190
Agua saborizada Levité pomelo 1,5 l|2980
Jugo Cepita naranja 1 l|3400
Agua tónica Schweppes 1,5 l|3900
"""),
    "Lácteos": ("https://www.jumbo.com.ar/lacteos/leches/las-tres-ninas?map=c%2Cc%2Ccategory-1", """
Leche La Serenísima entera sachet 1 l|2050|1
Leche La Serenísima descremada sachet 1 l|2050|1
Leche La Serenísima larga vida 1 l|3031|1
Yogur Yogurísimo frutilla 190 g|1800
Yogur Ser natural 190 g|1760
Manteca La Serenísima 200 g|4700
Queso cremoso Cremón 500 g|7800
Queso untable Casancrem clásico 290 g|5900
Crema de leche La Serenísima 200 ml|3400
Dulce de leche La Serenísima clásico 400 g|4175|1|https://diaonline.supermercadosdia.com.ar/desayuno-y-merienda/dulces-y-untables
"""),
    "Limpieza": ("https://diaonline.supermercadosdia.com.ar/limpieza/ropa-y-lavado/jabon-liquido", """
Jabón líquido Skip bio enzimas 800 ml|4740|1
Jabón líquido Ariel platinum 3 l|17490|1
Jabón líquido Ala matic 800 ml|5800
Detergente Magistral limón 750 ml|4200
Lavandina Ayudín clásica 1 l|2600
Lavandina Ayudín ropa blanca 2 l|4300
Suavizante Comfort concentrado 900 ml|6800
Limpiador Cif crema 750 g|5600
Desinfectante Lysoform aerosol 360 ml|7500
Limpiavidrios Cif 500 ml|4100
"""),
    "Higiene personal": ("https://diaonline.supermercadosdia.com.ar/perfumeria", """
Shampoo Sedal ceramidas 340 ml|6200
Acondicionador Sedal ceramidas 340 ml|6200
Shampoo Pantene restauración 400 ml|9800
Jabón Dove original 90 g|2900
Jabón Rexona antibacterial 90 g|2300
Pasta dental Colgate total 90 g|6800
Pasta dental Oral-B complete 70 g|4800
Desodorante Rexona women aerosol 150 ml|7000
Desodorante Axe body spray 150 ml|7600
Papel higiénico Higienol doble hoja 4 rollos|7200
"""),
    "Galletitas y snacks": ("https://diaonline.supermercadosdia.com.ar/Almac%C3%A9n/Picadas/Snacks/", """
Galletitas surtidas Bagley 400 g|3869|1|https://diaonline.supermercadosdia.com.ar/desayuno/galletitas-y-cereales/400?PS=16&map=c
Galletitas surtidas Diversión 400 g|3144|1|https://diaonline.supermercadosdia.com.ar/desayuno/galletitas-y-cereales/400?PS=16&map=c
Galletitas Oreo original 118 g|2900
Galletitas Chocolinas 250 g|3500
Galletitas Terrabusi variedad 400 g|4400
Galletitas Criollitas 300 g|2600
Papas fritas Lays clásicas 150 g|5900
Nachos Doritos queso 129 g|5850|1
Palitos salados Pehuamar 120 g|2400
Maní salado Pehuamar 150 g|3200
"""),
    "Conservas": ("https://diaonline.supermercadosdia.com.ar/almacen/conservas?page=4", """
Atún La Campagnola al natural 170 g|5800
Atún Arcor al aceite 170 g|5200
Choclo en granos Arcor 300 g|2600
Arvejas Arcor lata 300 g|2100
Jardinera Arcor lata 300 g|2300
Palmitos La Campagnola 400 g|8500
Duraznos al natural Arcor 820 g|5400
Peras en almíbar La Campagnola 820 g|5900
Aceitunas verdes Nucete 200 g|4300
Sardinas Gomes da Costa 125 g|4600
"""),
    "Pastas y harinas": ("https://diaonline.supermercadosdia.com.ar/almacen/pastas-y-arroces?page=4", """
Fideos Matarazzo spaghetti n°3 500 g|2200|1
Fideos Matarazzo mostachol n°52 500 g|2200|1
Fideos Lucchetti tirabuzón 500 g|2100
Fideos Don Vicente tallarín 500 g|3200
Fideos Terrabusi coditos 500 g|2200
Harina Pureza 0000 1 kg|2300
Harina Morixe 000 1 kg|1900
Harina Blancaflor leudante 1 kg|3200
Premezcla Chacabuco sin gluten 500 g|4900
Polenta Presto Pronta 500 g|1900
"""),
    "Aceites y condimentos": ("https://diaonline.supermercadosdia.com.ar/almacen/aceites-y-aderezos/aceites", """
Aceite girasol DIA 900 ml|3645|1
Aceite girasol Natura 1,5 l|7460|1
Aceite girasol Cañuelas 1,5 l|6985|1
Aceite girasol Cocinero 900 ml|4900
Aceite mezcla Cocinero 900 ml|4200
Aceite oliva La Toscana 250 ml|10700|1
Vinagre de alcohol Menoyo 1 l|2600
Vinagre de manzana Menoyo 500 ml|3200
Mayonesa Hellmann's 475 g|5400
Mostaza Savora 250 g|3100
"""),
    "Desayuno": ("https://diaonline.supermercadosdia.com.ar/desayuno-y-merienda/dulces-y-untables", """
Dulce de leche La Serenísima colonial 400 g|4990|1
Dulce de leche DIA 400 g|2900|1
Mermelada DIA frutos rojos 454 g|3580|1
Mermelada Arcor durazno 454 g|3900
Miel Aleluya pura 500 g|7800
Café Cabrales molido 250 g|8900
Café Nescafé dolca 170 g|12900
Yerba Taragüi clásica 500 g|4100
Yerba Playadito 1 kg|7600
Té La Virginia clásico 25 saquitos|2600
"""),
}


def products():
    result = []
    for category, (url, rows) in GROUPS.items():
        for line in rows.strip().splitlines():
            parts = line.split("|")
            result.append(DemoProduct(parts[0], category, int(parts[1]),
                                      parts[3] if len(parts) > 3 else url,
                                      len(parts) > 2 and parts[2] == "1"))
    assert len(result) == 100 and len({p.name for p in result}) == 100
    return result
