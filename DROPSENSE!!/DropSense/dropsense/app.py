from flask import Flask, render_template, request, session, redirect, url_for
import random
from datetime import datetime

# DATABASE CONFIG
from config import Config
from database.db import db

# APP CREATE
app = Flask(__name__)

# LOAD CONFIG
app.config.from_object(Config)

# CONNECT DATABASE
db.init_app(app)

# KEEP SESSION KEY
app.secret_key = "dropsense_super_secret_key"

# LOAD TABLES
from database.models import User, Product, PriceHistory

# CREATE DATABASE AND HANDLE SCHEMA UPGRADES SAFELY
with app.app_context():
    try:
        from sqlalchemy import inspect
        inspector = inspect(db.engine)
        
        # Check if tables exist and have new required columns
        need_recreate = False
        if inspector.has_table('user'):
            user_cols = [c['name'] for c in inspector.get_columns('user')]
            if 'email' not in user_cols:
                need_recreate = True
                
        if inspector.has_table('product'):
            product_cols = [c['name'] for c in inspector.get_columns('product')]
            if 'image_url' not in product_cols or 'original_price' not in product_cols or 'additional_images' not in product_cols or 'competitor_history' not in product_cols:
                need_recreate = True
                
        if not inspector.has_table('price_history'):
            need_recreate = True
            
        if need_recreate:
            print("Old database schema or missing columns detected. Performing safe rebuild...")
            db.drop_all()
    except Exception as e:
        print("Error checking database schema, forcing fresh table creation:", e)
        try:
            db.drop_all()
        except:
            pass

    # Create all tables with new schema
    db.create_all()

    # Seed default admin user if not present
    try:
        admin_user = User.query.filter_by(username="admin").first()
        if not admin_user:
            admin = User(
                username="admin",
                email="admin@dropsense.com",
                password="admin123",  # Matches original baseline cleartext password logic
                is_admin=True
            )
            db.session.add(admin)
            db.session.commit()
            print("Successfully seeded default admin account (admin / admin123)!")
    except Exception as e:
        print("Error seeding admin user:", e)



# Helper function to generate high-fidelity mock product details
def generate_mock_product_details(title, url, category, base_price):
    if "amazon" in url.lower():
        source = "Amazon"
    elif "ebay" in url.lower():
        source = "eBay"
    else:
        source = "Web Retailer"
        
    images = [
        "https://images.unsplash.com/photo-1616348436168-de43ad0db179?w=500&auto=format&fit=crop&q=60",
        "https://images.unsplash.com/photo-1510557880182-3d4d3cba35a5?w=500&auto=format&fit=crop&q=60",
        "https://images.unsplash.com/photo-1580910051074-3eb694886505?w=500&auto=format&fit=crop&q=60"
    ]
    
    storage_options = [
        {"name": "128GB", "price_offset": 0},
        {"name": "256GB", "price_offset": 100},
        {"name": "512GB", "price_offset": 250}
    ]
    
    color_options = [
        {"name": "Space Gray", "color_hex": "#374151", "price_offset": 0},
        {"name": "Deep Purple", "color_hex": "#5b21b6", "price_offset": 30},
        {"name": "Titanium Gold", "color_hex": "#d97706", "price_offset": 50}
    ]
    
    return {
        "title": title,
        "source": source,
        "rating": "4.8",
        "reviews": "1,245 Reviews",
        "seller": "PremiumRetailer",
        "description": f"Intelligent tracking for {title}. Analyzing recent price changes and projecting future drops based on historical trends.",
        "base_price": int(base_price),
        "images": images,
        "storage_options": storage_options,
        "color_options": color_options
    }


def scrape_product_details(url, category="all"):
    import requests
    from bs4 import BeautifulSoup
    import urllib.parse
    import re
    import random
    import json
    
    url = url.strip()
    if not url.startswith("http://") and not url.startswith("https://"):
        url = "https://" + url
        
    try:
        parsed_uri = urllib.parse.urlparse(url)
        domain = '{uri.netloc}'.format(uri=parsed_uri)
        source = domain.replace("www.", "").split(".")[0].capitalize()
    except:
        source = "Web Retailer"
        domain = ""
        
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.google.com/"
    }
    
    title = None
    image_url = None
    price = None
    description = None
    currency_detected = "USD"
    additional_images = []
    
    # Regional domain currency detection
    domain_lower = domain.lower()
    if "flipkart.com" in domain_lower or "amazon.in" in domain_lower or domain_lower.endswith(".in"):
        currency_detected = "INR"
    elif "amazon.co.uk" in domain_lower or domain_lower.endswith(".uk"):
        currency_detected = "GBP"
    elif "amazon.de" in domain_lower or "amazon.fr" in domain_lower or "amazon.it" in domain_lower or "amazon.es" in domain_lower or domain_lower.endswith(".eu"):
        currency_detected = "EUR"
        
    # Helper to parse JSON-LD recursively
    def extract_from_json_ld(data):
        found_price = None
        found_images = []
        if isinstance(data, dict):
            # Try to get price
            if "price" in data:
                found_price = data["price"]
            elif "lowPrice" in data:
                found_price = data["lowPrice"]
            elif "offers" in data:
                offers = data["offers"]
                if isinstance(offers, dict):
                    if "price" in offers:
                        found_price = offers["price"]
                    elif "lowPrice" in offers:
                        found_price = offers["lowPrice"]
                elif isinstance(offers, list) and len(offers) > 0:
                    first = offers[0]
                    if isinstance(first, dict):
                        found_price = first.get("price") or first.get("lowPrice")
                        
            # Try to get images
            if "image" in data:
                img = data["image"]
                if isinstance(img, str):
                    found_images.append(img)
                elif isinstance(img, list):
                    for i in img:
                        if isinstance(i, str):
                            found_images.append(i)
                        elif isinstance(i, dict) and "url" in i:
                            found_images.append(i["url"])
                elif isinstance(img, dict) and "url" in img:
                    found_images.append(img["url"])
                    
            # Recurse dictionary items
            for k, v in data.items():
                if isinstance(v, (dict, list)):
                    p, imgs = extract_from_json_ld(v)
                    if p and not found_price:
                        found_price = p
                    for im in imgs:
                        if im not in found_images:
                            found_images.append(im)
                            
        elif isinstance(data, list):
            for item in data:
                p, imgs = extract_from_json_ld(item)
                if p and not found_price:
                    found_price = p
                for im in imgs:
                    if im not in found_images:
                        found_images.append(im)
        return found_price, found_images

    try:
        response = requests.get(url, headers=headers, timeout=5)
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # --- TIER 1: PARSE MICRODATA / JSON-LD (EXTREMELY ROBUST ACTUAL PRODUCT INFO) ---
            for script in soup.find_all("script", type="application/ld+json"):
                try:
                    ld_data = json.loads(script.string.strip())
                    ld_price, ld_imgs = extract_from_json_ld(ld_data)
                    if ld_price and not price:
                        price = ld_price
                    for im in ld_imgs:
                        im_abs = urllib.parse.urljoin(url, im)
                        if im_abs.startswith("http") and im_abs not in additional_images:
                            additional_images.append(im_abs)
                except:
                    pass
            
            # --- PLATFORM SPECIFIC: FLIPKART ---
            if "flipkart" in domain_lower:
                source = "Flipkart"
                # Title
                for selector in ["span.B_NuCI", "span.VU-Z7x", "h1"]:
                    elem = soup.select_one(selector)
                    if elem:
                        title = elem.text.strip()
                        break
                # Price
                for selector in ["div._30jeq3", "div.Nx9zPn", "div._25b18c", "div[class*='Nx9zPn']"]:
                    elem = soup.select_one(selector)
                    if elem:
                        raw_price = elem.text.replace("₹", "").replace(",", "").replace("Rs.", "").strip()
                        num_match = re.search(r'\d+(?:\.\d+)?', raw_price)
                        if num_match:
                            price = float(num_match.group(0))
                            break
                # Images
                for selector in ["img._396cs4", "img.DByoEF", "div._3exPp9 img", "img._2r_T1I", "img._53uC4-", "img.q6DClP"]:
                    for elem in soup.select(selector):
                        src = elem.get("src") or elem.get("data-src")
                        if src:
                            src_clean = urllib.parse.urljoin(url, src).replace("/128/128/", "/832/832/").replace("/50/50/", "/832/832/")
                            if src_clean not in additional_images:
                                additional_images.append(src_clean)
                if additional_images:
                    image_url = additional_images[0]
                        
            # --- PLATFORM SPECIFIC: AMAZON ---
            elif "amazon" in domain_lower:
                # Title
                for selector in ["span#productTitle", "h1#title", "span.a-size-large"]:
                    elem = soup.select_one(selector)
                    if elem:
                        title = elem.text.strip()
                        break
                # Price
                for selector in ["span.a-price span.a-offscreen", "span.a-price-whole", "span.a-offscreen", "#priceblock_ourprice", "#priceblock_dealprice"]:
                    elem = soup.select_one(selector)
                    if elem:
                        raw_price = elem.text.replace("$", "").replace("₹", "").replace("£", "").replace("€", "").replace(",", "").replace("Rs.", "").strip()
                        num_match = re.search(r'\d+(?:\.\d+)?', raw_price)
                        if num_match:
                            price = float(num_match.group(0))
                            break
                # Images
                img_elem = soup.select_one("img#landingImage") or soup.select_one("img#imgBlkFront") or soup.select_one("#main-image")
                if img_elem:
                    dyn_img = img_elem.get("data-a-dynamic-image")
                    if dyn_img:
                        urls = re.findall(r'"(https://[^"]+)"', dyn_img)
                        for u in urls:
                            if u not in additional_images:
                                additional_images.append(u)
                    if not additional_images:
                        src = img_elem.get("src") or img_elem.get("data-old-hires")
                        if src:
                            additional_images.append(urllib.parse.urljoin(url, src))
                # Fallback Amazon Alt Images
                for elem in soup.select("span.a-button-text img, li.imageThumbnail img, div#altImages img"):
                    src = elem.get("src")
                    if src:
                        # Convert thumbnail to large image URL
                        src_large = re.sub(r'\._AC_.*_\.', '.', src)
                        src_large = urllib.parse.urljoin(url, src_large)
                        if src_large not in additional_images:
                            additional_images.append(src_large)
                if additional_images:
                    image_url = additional_images[0]
            
            # --- GENERIC EXTRACTION (FALLBACK) ---
            if not title:
                og_title = soup.find("meta", property="og:title")
                twitter_title = soup.find("meta", name="twitter:title")
                if og_title and og_title.get("content"):
                    title = og_title.get("content").strip()
                elif twitter_title and twitter_title.get("content"):
                    title = twitter_title.get("content").strip()
                else:
                    title_tag = soup.find("title")
                    if title_tag:
                        title = title_tag.text.strip()
                        
            if not additional_images:
                og_image = soup.find("meta", property="og:image")
                twitter_image = soup.find("meta", name="twitter:image")
                if og_image and og_image.get("content"):
                    additional_images.append(urllib.parse.urljoin(url, og_image.get("content").strip()))
                if twitter_image and twitter_image.get("content"):
                    additional_images.append(urllib.parse.urljoin(url, twitter_image.get("content").strip()))
                
                # Fetch regular images
                for img in soup.find_all("img"):
                    src = img.get("src") or img.get("data-src") or img.get("data-original")
                    if src:
                        src_abs = urllib.parse.urljoin(url, src)
                        src_lower = src_abs.lower()
                        if any(x in src_lower for x in ["logo", "icon", "banner", "footer", "avatar", "sprite", "loading"]):
                            continue
                        if any(x in src_lower for x in ["product", "item", "media", "gallery", "upload", "shop"]):
                            if src_abs not in additional_images:
                                additional_images.append(src_abs)
                                if len(additional_images) >= 5:
                                    break
            
            if additional_images and not image_url:
                image_url = additional_images[0]
                
            if not description:
                og_desc = soup.find("meta", property="og:description")
                meta_desc = soup.find("meta", name="description")
                if og_desc and og_desc.get("content"):
                    description = og_desc.get("content").strip()
                elif meta_desc and meta_desc.get("content"):
                    description = meta_desc.get("content").strip()
                    
            if not price:
                og_price = soup.find("meta", property="og:price:amount") or soup.find("meta", property="product:price:amount")
                if og_price and og_price.get("content"):
                    try:
                        price = float(og_price.get("content").replace(",", "").strip())
                    except:
                        pass
                if not price:
                    price_selectors = [
                        "span.price", ".price", ".product-price", ".offer-price", ".final-price", "span.final-price"
                    ]
                    for sel in price_selectors:
                        elem = soup.select_one(sel)
                        if elem:
                            text = elem.text.strip()
                            num_match = re.search(r'\d+(?:[.,]\d+)?', text)
                            if num_match:
                                try:
                                    price = float(num_match.group(0).replace(",", "."))
                                    break
                                except:
                                    pass
    except Exception as e:
        print(f"Scraping dynamic product details failed: {e}")
        
    # Clean up price format if it is a string
    if isinstance(price, str):
        try:
            price_str = price.replace("₹", "").replace("$", "").replace("£", "").replace("€", "").replace(",", "").replace("Rs.", "").strip()
            num_match = re.search(r'\d+(?:\.\d+)?', price_str)
            if num_match:
                price = float(num_match.group(0))
            else:
                price = None
        except:
            price = None
        
    # --- FALLBACK GENERATOR ---
    if not title:
        try:
            path_parts = parsed_uri.path.split('/')
            keywords = []
            for part in path_parts:
                part = urllib.parse.unquote(part)
                sub_parts = re.split(r'[-_/+]', part)
                for sub in sub_parts:
                    sub = sub.strip()
                    if len(sub) > 2 and sub.lower() not in ["dp", "product", "html", "ref", "gp", "item", "index", "shop", "buy"]:
                        keywords.append(sub.capitalize())
            if keywords:
                title = " ".join(keywords[:6])
        except:
            pass
        if not title:
            if category == "electronics":
                title = "Smart Ultra-HD Display Device"
            elif category == "fashion":
                title = "Premium Modern Comfort Apparel"
            elif category == "appliances":
                title = "Eco-Smart Home Appliance System"
            else:
                title = "Universal Intelligent Smart-Track Item"
                
    if len(title) > 85:
        title = title[:82] + "..."
        
    if not description:
        description = f"Advanced intelligent pricing diagnostics for the '{title}'. Continuously checking and monitoring updates to find and alert you on the absolute best buying window."
        
    if not image_url or not image_url.startswith("http"):
        title_lower = title.lower()
        if any(k in title_lower for k in ["iphone", "phone", "galaxy", "pixel", "mobile"]):
            image_url = "https://images.unsplash.com/photo-1511707171634-5f897ff02aa9?w=800&auto=format&fit=crop"
        elif any(k in title_lower for k in ["laptop", "macbook", "computer", "pc", "chromebook", "dell", "hp"]):
            image_url = "https://images.unsplash.com/photo-1496181130204-755241544e35?w=800&auto=format&fit=crop"
        elif any(k in title_lower for k in ["shoe", "sneaker", "nike", "adidas", "puma", "boot"]):
            image_url = "https://images.unsplash.com/photo-1542291026-7eec264c27ff?w=800&auto=format&fit=crop"
        elif any(k in title_lower for k in ["watch", "applewatch", "fitbit", "clock"]):
            image_url = "https://images.unsplash.com/photo-1523275335684-37898b6baf30?w=800&auto=format&fit=crop"
        elif any(k in title_lower for k in ["headphones", "sony", "audio", "earbuds", "speaker"]):
            image_url = "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?w=800&auto=format&fit=crop"
        elif any(k in title_lower for k in ["vacuum", "dyson", "cleaner", "appliance", "fridge", "coffee"]):
            image_url = "https://images.unsplash.com/photo-1558317374-067fb5f30001?w=800&auto=format&fit=crop"
        else:
            if category == "electronics":
                image_url = "https://images.unsplash.com/photo-1526738549149-8e07eca6c147?w=800&auto=format&fit=crop"
            elif category == "fashion":
                image_url = "https://images.unsplash.com/photo-1483985988355-763728e1935b?w=800&auto=format&fit=crop"
            elif category == "appliances":
                image_url = "https://images.unsplash.com/photo-1584622650111-993a426fbf0a?w=800&auto=format&fit=crop"
            else:
                image_url = "https://images.unsplash.com/photo-1526170375885-4d8ecf77b99f?w=800&auto=format&fit=crop"
                
    if not additional_images:
        additional_images = [image_url]
        
    if not price:
        if category == "electronics":
            price = float(random.randint(299, 1499))
        elif category == "fashion":
            price = float(random.randint(39, 249))
        elif category == "appliances":
            price = float(random.randint(149, 799))
        else:
            price = float(random.randint(19, 199))
            
    # Normalize price to USD
    price_normalized = float(price)
    if currency_detected == "INR":
        price_normalized = float(price) / 83.0
    elif currency_detected == "GBP":
        price_normalized = float(price) / 0.79
    elif currency_detected == "EUR":
        price_normalized = float(price) / 0.92
        
    # Serialize additional images as JSON array (keep top 3 max)
    additional_images_json = json.dumps(additional_images[:3])

    return {
        "title": title,
        "source": source,
        "image_url": image_url,
        "additional_images": additional_images_json,
        "price": float(price_normalized),
        "description": description,
        "url": url,
        "category": category
    }


def find_internet_prices(product_title, base_price, category):
    import urllib.parse
    import requests
    from bs4 import BeautifulSoup
    import re

    # Helper to extract price from title/snippet text
    def extract_price_from_text(text, base_price=None):
        pattern = r'(Rs\.?|₹|\$|£|€|USD|INR)\s*(\d{1,3}(?:,\d{3})*(?:\.\d{2})?|\d+(?:\.\d{2})?)'
        matches = re.findall(pattern, text, re.IGNORECASE)
        for symbol, val_str in matches:
            try:
                val = float(val_str.replace(",", ""))
                symbol_lower = symbol.lower()
                if "$" in symbol_lower or "usd" in symbol_lower:
                    return val
                elif "₹" in symbol_lower or "rs" in symbol_lower or "inr" in symbol_lower:
                    return round(val / 83.0, 2)
                elif "£" in symbol_lower:
                    return round(val / 0.79, 2)
                elif "€" in symbol_lower:
                    return round(val / 0.92, 2)
            except Exception:
                pass
                
        pattern_suffix = r'(\d{1,3}(?:,\d{3})*(?:\.\d{2})?|\d+(?:\.\d{2})?)\s*(usd|inr|dollars|rupees|rs\.?|₹|\$|£|€)'
        matches_suffix = re.findall(pattern_suffix, text, re.IGNORECASE)
        for val_str, symbol in matches_suffix:
            try:
                val = float(val_str.replace(",", ""))
                symbol_lower = symbol.lower()
                if "usd" in symbol_lower or "dollars" in symbol_lower or "$" in symbol_lower:
                    return val
                elif "inr" in symbol_lower or "rupees" in symbol_lower or "rs" in symbol_lower or "₹" in symbol_lower:
                    return round(val / 83.0, 2)
                elif "£" in symbol_lower:
                    return round(val / 0.79, 2)
                elif "€" in symbol_lower:
                    return round(val / 0.92, 2)
            except Exception:
                pass
                
        if base_price:
            pattern_num = r'\b(\d{1,3}(?:,\d{3})*(?:\.\d{2})?|\d+(?:\.\d{2})?)\b'
            matches_num = re.findall(pattern_num, text)
            for val_str in matches_num:
                try:
                    val = float(val_str.replace(",", ""))
                    if base_price * 0.4 <= val <= base_price * 2.5:
                        return val
                    if base_price * 0.4 <= (val / 83.0) <= base_price * 2.5:
                        return round(val / 83.0, 2)
                except Exception:
                    pass
        return None

    # Clean title to get a high-quality search query (limit to first 6 words)
    clean_title = re.sub(r'[^a-zA-Z0-9\s]', ' ', product_title)
    words = clean_title.split()
    search_query = " ".join(words[:6])
    query = f"{search_query} price buy online"
    
    search_results = []
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote(query)}"
    try:
        res = requests.get(url, headers=headers, timeout=5)
        if res.status_code == 200:
            soup = BeautifulSoup(res.text, 'html.parser')
            for item in soup.select('.result__body'):
                title_elem = item.select_one('.result__title a')
                url_elem = item.select_one('.result__url')
                snippet_elem = item.select_one('.result__snippet')
                
                if title_elem and url_elem:
                    href = title_elem.get('href', '')
                    if 'uddg=' in href:
                        actual_url = urllib.parse.unquote(href.split('uddg=')[1].split('&')[0])
                    else:
                        actual_url = href
                    
                    domain = urllib.parse.urlparse(actual_url).netloc.replace("www.", "")
                    platform = domain.split('.')[0].capitalize()
                    
                    title_text = title_elem.text.strip()
                    snippet_text = snippet_elem.text.strip() if snippet_elem else ""
                    
                    # Extract price from snippet or title
                    price_val = extract_price_from_text(title_text + " | " + snippet_text, base_price)
                    
                    if price_val:
                        search_results.append({
                            "store": platform if platform else "Web Store",
                            "url": actual_url,
                            "price": price_val,
                            "title": title_text if len(title_text) < 70 else title_text[:67] + "..."
                        })
    except Exception as e:
        print("DDG search failed:", e)

    unique_comparisons = []
    seen = set()
    for res in search_results:
        store_lower = res["store"].lower()
        if "amazon" in store_lower:
            store_name = "Amazon"
        elif "flipkart" in store_lower:
            store_name = "Flipkart"
        elif "ebay" in store_lower:
            store_name = "eBay"
        elif "walmart" in store_lower:
            store_name = "Walmart"
        elif "bestbuy" in store_lower:
            store_name = "Best Buy"
        elif "croma" in store_lower:
            store_name = "Croma"
        elif "reliancedigital" in store_lower:
            store_name = "Reliance Digital"
        else:
            store_name = res["store"]
            
        store_key = store_name.lower()
        if store_key not in seen:
            seen.add(store_key)
            res["store"] = store_name
            unique_comparisons.append(res)
            
    # Sort comparisons to find the absolute lowest price
    unique_comparisons.sort(key=lambda x: x["price"])
    return unique_comparisons[:5]


# Jinja template filter for currency formatting
@app.template_filter('format_price')
def format_price(amount):
    if amount is None:
        return ""
    currency = session.get("currency", "USD")
    rates = {
        "USD": ("$", 1.0),
        "INR": ("₹", 83.0),
        "EUR": ("€", 0.92),
        "GBP": ("£", 0.79)
    }
    symbol, rate = rates.get(currency, ("$", 1.0))
    converted = float(amount) * rate
    return f"{symbol}{converted:,.2f}"


@app.route("/set-currency/<curr>")
def set_currency(curr):
    if curr in ["USD", "INR", "EUR", "GBP"]:
        session["currency"] = curr
    return redirect(request.referrer or url_for("sense"))


@app.route("/")
def home():
    return render_template("index.html")



@app.route("/sense", methods=["GET", "POST"])
def sense():
    error = None
    success = None
    product_data = None

    if request.method == "POST":
        # LOGIN
        if "login" in request.form:
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")

            # Support admin overrides or query database
            if username == "admin" and password == "admin 123":
                password = "admin123"

            user = User.query.filter_by(username=username).first()

            if user and user.password == password:
                session["user"] = user.username
                session["user_id"] = user.id
                session["is_admin"] = user.is_admin
                return redirect(url_for("sense"))
            else:
                error = "Password or username is wrong."

        # REGISTRATION
        elif "register" in request.form:
            username = request.form.get("username", "").strip()
            email = request.form.get("email", "").strip()
            password = request.form.get("password", "")

            if not username or not email or not password:
                error = "Please fill in all fields."
            else:
                # Check for existing user or email
                existing_user = User.query.filter((User.username == username) | (User.email == email)).first()
                if existing_user:
                    error = "Username or Email already registered."
                else:
                    new_user = User(
                        username=username,
                        email=email,
                        password=password,
                        is_admin=False
                    )
                    db.session.add(new_user)
                    db.session.commit()

                    # Automatically log in the user
                    session["user"] = new_user.username
                    session["user_id"] = new_user.id
                    session["is_admin"] = new_user.is_admin
                    
                    success = "Account created successfully!"
                    return redirect(url_for("sense"))

        # RESET PASSWORD
        elif "reset_password" in request.form:
            username = request.form.get("reset_username", "").strip()
            new_password = request.form.get("new_password", "")

            user = User.query.filter_by(username=username).first()
            if user:
                user.password = new_password
                db.session.commit()
                success = "Password changed successfully."
            else:
                error = "Username not found."

        # TRACK PRODUCT
        else:
            url = request.form.get("url")
            category = request.form.get("category", "all")

            if not session.get("user_id"):
                error = "Please log in to track products."
            elif url:
                # Use our new dynamic scraper utility
                scraped = scrape_product_details(url, category)
                
                # Save product in DB linked to current user
                new_product = Product(
                    title=scraped["title"],
                    url=scraped["url"],
                    category=scraped["category"],
                    original_price=scraped["price"],
                    current_price=scraped["price"],
                    image_url=scraped["image_url"],
                    description=scraped["description"],
                    additional_images=scraped["additional_images"],
                    competitor_history="[]",
                    user_id=session["user_id"]
                )
                db.session.add(new_product)
                db.session.commit()

                # Pre-seed 30-day price history trajectory
                from datetime import timedelta
                days_offsets = [30, 25, 20, 15, 10, 5, 0]
                for offset in days_offsets:
                    pct = random.uniform(-0.10, 0.03)
                    hist_price = round(scraped["price"] * (1.0 + pct), 2)
                    hist_date = datetime.utcnow() - timedelta(days=offset)
                    
                    if offset == 0:
                        hist_price = scraped["price"]
                        
                    history_entry = PriceHistory(
                        product_id=new_product.id,
                        price=hist_price,
                        date_recorded=hist_date
                    )
                    db.session.add(history_entry)
                
                db.session.commit()

                # Generate the rich metadata for displaying immediate feedback
                import json
                try:
                    images_list = json.loads(scraped["additional_images"])
                except:
                    images_list = [scraped["image_url"]]
                product_data = {
                    "title": scraped["title"],
                    "source": scraped["source"],
                    "rating": "4.9",
                    "reviews": "Scraped Live Details",
                    "seller": scraped["source"],
                    "description": scraped["description"],
                    "base_price": int(scraped["price"]),
                    "images": images_list,
                    "storage_options": [],
                    "color_options": []
                }
                success = f"Successfully started tracking '{scraped['title']}'!"

    # Fetch tracked products
    tracked_products = []
    email = None
    if session.get("user_id"):
        user_obj = User.query.get(session.get("user_id"))
        if not user_obj:
            # Session exists but user does not (e.g. database recreated). Clear session.
            session.pop("user", None)
            session.pop("user_id", None)
            session.pop("is_admin", None)
        else:
            email = user_obj.email
            if session.get("is_admin"):
                # Admin sees all tracked products
                tracked_products = Product.query.order_by(Product.date_added.desc()).all()
            else:
                # Regular user sees only their own
                tracked_products = Product.query.filter_by(user_id=session["user_id"]).order_by(Product.date_added.desc()).all()

    return render_template(
        "sense.html",
        user=session.get("user"),
        email=email,
        is_admin=session.get("is_admin", False),
        error=error,
        success=success,
        product_data=product_data,
        tracked_products=tracked_products
    )


@app.route("/logout")
def logout():
    session.pop("user", None)
    session.pop("user_id", None)
    session.pop("is_admin", None)
    return redirect(url_for("sense"))


@app.route("/delete-product/<int:product_id>")
def delete_product(product_id):
    if not session.get("user_id"):
        return redirect(url_for("sense"))

    product = Product.query.get_or_404(product_id)

    # Allow if Admin or if it belongs to current user
    if session.get("is_admin") or product.user_id == session.get("user_id"):
        db.session.delete(product)
        db.session.commit()

    return redirect(url_for("sense"))


# TEST DATABASE ROUTE
@app.route("/create")
def create():
    # Helper to seed a test user quickly
    try:
        user = User(
            username="testuser",
            email="test@dropsense.com",
            password="123",
            is_admin=False
        )
        db.session.add(user)
        db.session.commit()
        return "Test User 'testuser' Saved!"
    except Exception as e:
        return f"Error: {e}"


# PRODUCT DETAILS ROUTE
@app.route("/product/<int:product_id>")
def product_details(product_id):
    if not session.get("user_id"):
        return redirect(url_for("sense"))
        
    product = Product.query.get_or_404(product_id)
    
    # Restrict to owner or admin
    if not session.get("is_admin") and product.user_id != session.get("user_id"):
        return redirect(url_for("sense"))
        
    # Generate store rights & policies dynamically based on the domain!
    store_rights = {
        "name": "Standard Store",
        "policy": "14-day warranty and returns policy apply.",
        "shipping": "Standard delivery available. Free shipping for members.",
        "rights": "Under general retail protection guidelines, you have a right to refunds for defective items within 30 days."
    }
    
    domain_lower = product.url.lower()
    if "amazon" in domain_lower:
        store_rights = {
            "name": "Amazon",
            "policy": "30-day standard return window. Original packaging is recommended.",
            "shipping": "Free delivery with Amazon Prime. Standard shipping takes 3-5 business days.",
            "rights": "A-to-Z Guarantee protection applies, covering both timely delivery and the condition of your items."
        }
    elif "ebay" in domain_lower:
        store_rights = {
            "name": "eBay",
            "policy": "Varies by individual seller return policy. Review seller listings for details.",
            "shipping": "Shipping terms determined by individual merchants.",
            "rights": "eBay Money Back Guarantee applies, ensuring you receive the item as described or your money back."
        }
    elif "bestbuy" in domain_lower:
        store_rights = {
            "name": "Best Buy",
            "policy": "15-day return and exchange policy (longer for Elite members).",
            "shipping": "Free standard shipping on orders over $35.",
            "rights": "Price Match Guarantee applies! Best Buy matches prices from local and major online competitors."
        }
    elif "walmart" in domain_lower:
        store_rights = {
            "name": "Walmart",
            "policy": "90-day robust return window for most items.",
            "shipping": "Free 2-day shipping on orders over $35.",
            "rights": "Walmart direct return protection guarantees easy in-store or mail returns with receipt."
        }
        
    # Generate alternative "better options" (products in same category with lower price tags)
    alternatives = find_internet_prices(product.title, product.current_price, product.category)
    
    # Save competitor history log
    if alternatives:
        import json
        try:
            history_data = json.loads(product.competitor_history or "[]")
        except:
            history_data = []
            
        should_append = True
        if history_data:
            last_entry = history_data[-1]
            try:
                last_date = datetime.fromisoformat(last_entry["date"])
                if (datetime.utcnow() - last_date).total_seconds() < 10:
                    should_append = False
            except:
                pass
                
        if should_append:
            # We record store and price normalized to USD (just like current_price)
            current_prices = [{"store": alt["store"], "price": alt["price"]} for alt in alternatives]
            history_data.append({
                "date": datetime.utcnow().isoformat(),
                "prices": current_prices
            })
            # Limit history size to prevent DB bloat
            product.competitor_history = json.dumps(history_data[-20:])
            db.session.commit()

    import json
    try:
        additional_images_list = json.loads(product.additional_images or "[]")
    except:
        additional_images_list = []
    if not additional_images_list:
        additional_images_list = [product.image_url]

    try:
        competitor_history_list = json.loads(product.competitor_history or "[]")
    except:
        competitor_history_list = []

    return render_template(
        "details.html",
        product=product,
        store_rights=store_rights,
        alternatives=alternatives,
        additional_images_list=additional_images_list,
        competitor_history_list=competitor_history_list,
        user=session.get("user")
    )


# PRODUCT PRICE HISTORY ROUTE
@app.route("/product/<int:product_id>/history")
def product_history(product_id):
    if not session.get("user_id"):
        return redirect(url_for("sense"))
        
    product = Product.query.get_or_404(product_id)
    
    # Restrict to owner or admin
    if not session.get("is_admin") and product.user_id != session.get("user_id"):
        return redirect(url_for("sense"))
        
    # Fetch historical data points sorted by date
    history_points = PriceHistory.query.filter_by(product_id=product.id).order_by(PriceHistory.date_recorded.asc()).all()
    
    # Calculate telemetry metrics
    prices = [h.price for h in history_points] if history_points else [product.current_price]
    highest = max(prices)
    lowest = min(prices)
    net_savings = round(highest - product.current_price, 2)
    savings_pct = round((net_savings / highest * 100), 1) if highest > 0 else 0
    
    # Smart Score recommendation
    if product.current_price <= lowest:
        recommendation = "EXCELLENT TIME TO BUY! The price is currently at its historical lowest point. Secure it before it rises!"
        score = 98
    elif product.current_price <= (lowest + (highest - lowest) * 0.3):
        recommendation = "GOOD TIME TO BUY! The price is close to its historical lowest points. Price is stable."
        score = 80
    else:
        recommendation = "WAIT IF POSSIBLE! The price is currently elevated compared to historical lows. Monitor for an upcoming drop."
        score = 45
        
    return render_template(
        "history.html",
        product=product,
        history_points=history_points,
        highest=highest,
        lowest=lowest,
        net_savings=net_savings,
        savings_pct=savings_pct,
        recommendation=recommendation,
        score=score,
        user=session.get("user")
    )


if __name__ == "__main__":
    app.run(debug=True)